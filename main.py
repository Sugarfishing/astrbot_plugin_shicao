# -*- coding: utf-8 -*-
"""
astrbot_plugin_shicao — 大衍蓍草卜筮法插件
基于《周易·系辞上传》所载大衍之数五十，其用四十有九，四营而成易，十有八变而成卦。

算法流程：
  1. 取五十策（蓍草），弃一不用 → 四十九策
  2. 每一爻经三变（分二、挂一、揲四、归奇） → 得六/七/八/九
  3. 六爻自下而上，共十八变 → 得一卦（本卦）
  4. 老阳(9)、老阴(6)为变爻，翻转变爻 → 得变卦（之卦）
  5. 依朱熹断卦法推出卦辞/爻辞用于解卦
"""

import os
import sys
import random
from datetime import datetime

# 确保插件目录可导入
_plugin_dir = os.path.dirname(__file__)
if _plugin_dir not in sys.path:
    sys.path.insert(0, _plugin_dir)

from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, register
from astrbot.api import logger
import astrbot.api.message_components as Comp

from gua_data import HEXAGRAMS, TRIGRAMS

# ─── 爻象常量 ───
OLD_YIN = 6    # 老阴 ⚋✕ → 变阳
YOUNG_YANG = 7  # 少阳 ⚊
YOUNG_YIN = 8   # 少阴 ⚋
OLD_YANG = 9    # 老阳 ⚊○ → 变阴

LINE_NAMES = ["初", "二", "三", "四", "五", "上"]
LINE_UNICODE = {
    OLD_YIN:   "━ ━✕",
    YOUNG_YANG: "━━━",
    YOUNG_YIN:  "━ ━",
    OLD_YANG:   "━━━○",
}

# 爻类型名称
LINE_TYPE = {
    OLD_YIN:    "老阴",
    YOUNG_YANG: "少阳",
    YOUNG_YIN:  "少阴",
    OLD_YANG:   "老阳",
}

# ─── 断卦规则（基于朱熹《易学启蒙》）───
# 0 变爻：用本卦卦辞
# 1 变爻：用本卦变爻爻辞
# 2 变爻：以上爻爻辞为主
# 3 变爻：参本卦之卦卦辞
# 4 变爻：用之卦不变爻（取下）
# 5 变爻：用之卦不变爻
# 6 变爻：用之卦卦辞（乾/坤另用用九/用六）


@register("astrbot_plugin_shicao", "buddy", "大衍蓍草卜筮法插件", "1.0.0")
class ShiCaoPlugin(Star):

    def __init__(self, context: Context):
        super().__init__(context)
        self._initialized = True

    async def initialize(self):
        if len(HEXAGRAMS) != 64:
            logger.error(f"卦象数据异常：期望64卦，实际{len(HEXAGRAMS)}")
        else:
            logger.info("蓍草卜筮插件已就绪，六十四卦数据完整")

    # ────────────────────── 蓍草算法核心 ──────────────────────

    def _successively_divide(self, stalks: int) -> tuple:
        """
        执行一次「四营」：分二、挂一、揲四、归奇
        返回 (本次除去之策数, 剩余策数)
        """
        # 分而为二以象两
        left = random.randint(1, stalks - 1)
        right = stalks - left

        # 挂一以象三（从右策取一策）
        right -= 1
        hung = 1

        # 揲之以四以象四时（左策按四计数）
        left_mod = left % 4
        if left_mod == 0:
            left_mod = 4

        # 归奇于扐以象闰（右策按四计数）
        right_mod = right % 4
        if right_mod == 0:
            right_mod = 4

        removed = hung + left_mod + right_mod
        remaining = stalks - removed
        return removed, remaining

    def _three_changes(self) -> tuple:
        """
        三变成一爻。
        返回 (爻值:6/7/8/9, 三变明细: [(除去,剩余), ...])
        """
        stalks = 49  # 大衍之数五十，其用四十有九
        changes_detail = []

        for _ in range(3):
            removed, stalks = self._successively_divide(stalks)
            changes_detail.append((removed, stalks))

        # 最终剩余策数 / 4 → 爻数
        line_value = stalks // 4  # 6, 7, 8, 9
        return line_value, changes_detail

    def _divine_hexagram(self, verbose: bool = False) -> dict:
        """
        起卦：六爻自下而上（初→上）。
        返回：
        {
            "lines": [line_value...],      # 6个爻值，自下而上
            "details": [[(r,s),(r,s),(r,s)], ...],  # 每爻三变明细
            "orig_binary": int,            # 本卦二进制索引
            "changed_binary": int | None,  # 变卦二进制索引
            "changing": [(idx, old_val, new_val), ...],  # 变爻详情
        }
        """
        lines = []
        details = []

        for i in range(6):
            lv, cd = self._three_changes()
            lines.append(lv)
            details.append(cd)

        # 计算本卦二进制
        orig_binary = 0
        for i, lv in enumerate(lines):
            if lv in (YOUNG_YANG, OLD_YANG):
                orig_binary |= (1 << i)

        # 计算变卦二进制（翻转老阴、老阳）
        changed_lines = []
        changed_binary = orig_binary
        for i, lv in enumerate(lines):
            if lv == OLD_YANG:   # 阳爻变阴爻
                changed_lines.append((i, OLD_YANG, YOUNG_YIN))
                changed_binary &= ~(1 << i)
            elif lv == OLD_YIN:   # 阴爻变阳爻
                changed_lines.append((i, OLD_YIN, YOUNG_YANG))
                changed_binary |= (1 << i)

        return {
            "lines": lines,
            "details": details,
            "orig_binary": orig_binary,
            "changed_binary": changed_binary if changed_lines else None,
            "changing": changed_lines,
        }

    # ────────────────────── 断卦逻辑 ──────────────────────

    def _interpret(self, result: dict) -> str:
        """
        根据变爻数量推演出对应的断辞。
        规则参考朱熹《易学启蒙》。
        """
        changing = result["changing"]
        num_changing = len(changing)
        lines = result["lines"]
        orig = HEXAGRAMS[result["orig_binary"]]

        if num_changing == 0:
            # 六爻皆静 → 用本卦卦辞
            return f"【断曰】六爻皆静，以本卦卦辞为断：\n      「{orig['guaci']}」"

        elif num_changing == 1:
            # 一爻变 → 用本卦该爻爻辞
            idx = changing[0][0]
            yaoci = orig["yaoci"][idx]
            pos_name = self._get_line_name(idx, lines[idx])
            return f"【断曰】一爻变，以本卦变爻之辞为断：\n      {pos_name}：{yaoci}"

        elif num_changing == 2:
            # 二爻变 → 以上爻爻辞为主
            idx = changing[1][0]  # 上爻
            yaoci = orig["yaoci"][idx]
            pos_name = self._get_line_name(idx, lines[idx])
            idx2 = changing[0][0]
            pos2 = self._get_line_name(idx2, lines[idx2])
            return (
                f"【断曰】二爻变，以本卦上爻之辞为主，参下爻：\n"
                f"      {pos_name}：{yaoci}\n"
                f"      （参：{pos2}：{orig['yaoci'][idx2]}）"
            )

        elif num_changing == 3:
            # 三爻变 → 参本卦、之卦卦辞
            changed = HEXAGRAMS[result["changed_binary"]]
            return (
                f"【断曰】三爻变，参本卦与之卦卦辞：\n"
                f"      本卦「{orig['name']}」：{orig['guaci']}\n"
                f"      之卦「{changed['name']}」：{changed['guaci']}"
            )

        elif num_changing == 4:
            # 四爻变 → 用之卦中两个不变爻（取下爻）
            changed = HEXAGRAMS[result["changed_binary"]]
            static = [
                i for i, lv in enumerate(lines)
                if lv not in (OLD_YIN, OLD_YANG)
            ]
            idx = static[0]  # 取下爻
            yaoci = changed["yaoci"][idx]
            pos_name = self._get_line_name(idx, lines[idx])
            return (
                f"【断曰】四爻变，以之卦不变爻辞为断：\n"
                f"      {pos_name}（不变）：{yaoci}"
            )

        elif num_changing == 5:
            # 五爻变 → 用之卦中唯一不变爻
            changed = HEXAGRAMS[result["changed_binary"]]
            static = [
                i for i, lv in enumerate(lines)
                if lv not in (OLD_YIN, OLD_YANG)
            ]
            idx = static[0]
            yaoci = changed["yaoci"][idx]
            pos_name = self._get_line_name(idx, lines[idx])
            return (
                f"【断曰】五爻变，以之卦不变爻辞为断：\n"
                f"      {pos_name}（不变）：{yaoci}"
            )

        elif num_changing == 6:
            # 六爻皆变
            changed = HEXAGRAMS[result["changed_binary"]]
            # 乾卦用「用九」，坤卦用「用六」
            if orig["num"] == 1:
                return f"【断曰】六爻皆变，乾卦用「用九」：\n      「见群龙无首，吉。」"
            elif orig["num"] == 2:
                return f"【断曰】六爻皆变，坤卦用「用六」：\n      「利永贞。」"
            else:
                return (
                    f"【断曰】六爻皆变，以之卦卦辞为断：\n"
                    f"      之卦「{changed['name']}」：{changed['guaci']}"
                )

        return ""

    def _get_line_name(self, idx: int, line_value: int) -> str:
        """返回爻位的传统名称，如「初九」「六三」「上六」"""
        prefix = LINE_NAMES[idx]
        suffix = "九" if line_value in (YOUNG_YANG, OLD_YANG) else "六"
        return f"{prefix}{suffix}"

    # ────────────────────── 格式化输出 ──────────────────────

    def _format_result(self, result: dict) -> str:
        """将起卦结果格式化为文本"""
        lines = result["lines"]
        details = result["details"]
        changing = result["changing"]
        orig = HEXAGRAMS[result["orig_binary"]]

        changing_set = set(idx for idx, _, _ in changing)

        parts = []

        # ── 标题 ──
        parts.append("━━━━━━━━━━━━━━━━━━━━")
        parts.append("   🔮 大衍蓍草卜筮")
        parts.append("   《周易·系辞上传》")
        parts.append("━━━━━━━━━━━━━━━━━━━━")

        # ── 起卦过程 ──
        parts.append("\n【起卦过程】")
        for i in range(5, -1, -1):  # 从上到下列出
            lv = lines[i]
            cd = details[i]
            r1, _ = cd[0]
            r2, _ = cd[1]
            r3, _ = cd[2]
            final_stalks = cd[2][1]
            pos_name = self._get_line_name(i, lv)
            symbol = LINE_UNICODE[lv]
            type_name = LINE_TYPE[lv]
            changing_mark = " ← 变爻" if i in changing_set else ""
            parts.append(
                f"  {pos_name}  余{r1}+{r2}+{r3} → 盈{final_stalks}策 ÷4 = {lv}"
                f"  {type_name} {symbol}{changing_mark}"
            )

        # ── 本卦 ──
        parts.append(f"\n【本卦】{orig['symbol']}  {orig['name']}（第{orig['num']}卦）")
        # 上下卦分析
        lower_tri = orig["name"][0]  # 卦名第一字为下卦自然物
        upper_tri = orig["name"][1]  # 卦名第二字为上卦自然物
        lower_trigram_val = result["orig_binary"] & 7
        upper_trigram_val = (result["orig_binary"] >> 3) & 7
        lower_info = TRIGRAMS[lower_trigram_val]
        upper_info = TRIGRAMS[upper_trigram_val]
        parts.append(
            f"  下卦 {lower_info['symbol']}{lower_info['name']}（{lower_info['nature']}）"
            f"　上卦 {upper_info['symbol']}{upper_info['name']}（{upper_info['nature']}）"
        )
        parts.append(f"  大象：「{orig['daxiang']}」")
        parts.append(f"  卦辞：「{orig['guaci']}」")

        # ── 变卦 ──
        if result["changed_binary"] is not None:
            changed = HEXAGRAMS[result["changed_binary"]]
            parts.append(f"\n【之卦 / 变卦】{changed['symbol']}  {changed['name']}（第{changed['num']}卦）")
            parts.append(f"  大象：「{changed['daxiang']}」")
            parts.append(f"  卦辞：「{changed['guaci']}」")

            # 变爻列表
            parts.append("\n【变爻明细】")
            for idx, old_val, new_val in changing:
                pos_name = self._get_line_name(idx, lines[idx])
                old_type = LINE_TYPE[old_val]
                new_type = LINE_TYPE[new_val]
                parts.append(f"  {pos_name}：{old_type}({LINE_UNICODE[old_val]}) → {new_type}")
        else:
            parts.append("\n【变爻】无（六爻皆静）")

        # ── 断卦 ──
        parts.append("")
        parts.append(self._interpret(result))

        # ── 占卜信息 ──
        parts.append(f"\n━━━━━━━━━━━━━━━━━━━━")
        parts.append(f"  📅 占日：{datetime.now().strftime('%Y年%m月%d日 %H:%M')}")

        return "\n".join(parts)

    # ────────────────────── 命令处理 ──────────────────────

    @filter.command("蓍草")
    async def shicao_divine(self, event: AstrMessageEvent):
        """主命令：/蓍草  大衍蓍草卜筮法起卦"""
        user_id = event.get_sender_id()

        # 起卦
        try:
            result = self._divine_hexagram()
            text = self._format_result(result)

            logger.info(f"用户 {user_id} 完成蓍草卜筮，本卦={HEXAGRAMS[result['orig_binary']]['name']}")

            yield event.plain_result(text)

        except Exception as e:
            logger.error(f"起卦异常: {e}")
            yield event.plain_result("❌ 蓍草推演有扰，请稍后再试。")

    @filter.command("大衍")
    async def dayan_divine(self, event: AstrMessageEvent):
        """备用命令：/大衍  同 /蓍草"""
        async for resp in self.shicao_divine(event):
            yield resp

    async def terminate(self):
        logger.info("蓍草卜筮插件已卸载")

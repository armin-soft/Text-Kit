"""پاک‌سازی فاصله‌های چسبیده به ایموجی.

نسخه ۱۲ از فهرست دستیِ بازه‌های یونیکد استفاده می‌کرد که ناقص و شکننده بود.
اینجا از کتابخانه `regex` و کلاس‌های یونیکد رسمی استفاده می‌شود
(`\\p{Extended_Pictographic}`، `\\p{Regional_Indicator}`) و متن بر اساس
«خوشه گرافیمی» (`\\X`) پیمایش می‌شود؛ بنابراین توالی‌های ZWJ، اصلاح‌گر رنگ پوست،
پرچم‌ها و keycap‌ها همگی یک واحد در نظر گرفته می‌شوند.

رفتار: فاصلهٔ تکی اطراف ایموجی بخشی از نگارش درست است و حفظ می‌شود (مثل
«سلام 😀 دنیا» در کپشن‌های فارسی)؛ فقط دو فاصله یا بیشتر به یک فاصله جمع می‌شوند.
"""

from __future__ import annotations

from pathlib import Path

import regex  # type: ignore[import-untyped]

from ..Core.Config import Config
from ..Core.Tool import Tool, TransformResult

#: یک خوشه گرافیمی که با یک پایه ایموجی شروع می‌شود
EMOJI_CLUSTER = regex.compile(
    r"^(?:\p{Regional_Indicator}{2}|[\p{Emoji_Presentation}\p{Extended_Pictographic}])",
)
GRAPHEMES = regex.compile(r"\X")
WHITESPACE_RUN = regex.compile(r"[ \t]+")


class EmojiSpacingTool(Tool):
    name = "emoji"
    title = "اصلاح فاصله ایموجی"
    description = "فاصله‌های اضافی (۲+) اطراف ایموجی را به یک فاصله تبدیل می‌کند"

    def __init__(self, config: Config | None = None) -> None:
        super().__init__(config)

    @staticmethod
    def is_emoji(cluster: str) -> bool:
        return bool(EMOJI_CLUSTER.match(cluster))

    def _clean_line(self, body: str) -> tuple[str, int]:
        graphemes = GRAPHEMES.findall(body)
        if not graphemes:
            return body, 0

        flags = [self.is_emoji(g) for g in graphemes]
        if not any(flags):
            return body, 0

        keep: list[str] = []
        changes = 0
        i, count = 0, len(graphemes)
        while i < count:
            if not WHITESPACE_RUN.fullmatch(graphemes[i]):
                keep.append(graphemes[i])
                i += 1
                continue

            # کل رشتهٔ فاصله/تب پشت‌سرهم را یک‌جا پردازش می‌کنیم
            j = i
            while j < count and WHITESPACE_RUN.fullmatch(graphemes[j]):
                j += 1

            left = graphemes[i - 1] if i > 0 else ""
            right = graphemes[j] if j < count else ""
            touches_emoji = (i > 0 and flags[i - 1] and bool(left.strip())) or (
                j < count and flags[j] and bool(right.strip())
            )
            has_content_both_sides = (
                i > 0 and bool(left.strip()) and j < count and bool(right.strip())
            )

            if touches_emoji and has_content_both_sides:
                if j - i > 1:
                    # فقط فاصله‌های «اضافی»: دو فاصله یا بیشتر → یک فاصله
                    keep.append(" ")
                    changes += 1
                else:
                    # فاصلهٔ تکی نگارش درست است — دست‌نخورده
                    keep.append(graphemes[i])
            else:
                keep.extend(graphemes[i:j])
            i = j

        return "".join(keep), changes

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        pieces: list[str] = []
        total = 0
        for raw in text.splitlines(keepends=True):
            body, ending = _split_ending(raw)
            if body:
                cleaned, changes = self._clean_line(body)
                total += changes
                body = cleaned
            pieces.append(body + ending)

        if total == 0:
            return TransformResult(text, 0)
        return TransformResult("".join(pieces), total, f"{total} فاصله اضافی کنار ایموجی اصلاح شد")


def _split_ending(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith(("\n", "\r")):
        return line[:-1], line[-1]
    return line, ""


__all__ = ["EMOJI_CLUSTER", "EmojiSpacingTool"]

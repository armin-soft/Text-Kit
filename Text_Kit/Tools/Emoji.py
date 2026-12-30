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

from ..Core.Tool import Tool, TransformResult
from .Blank_Lines import iter_lines as _iter_lines
from .Blank_Lines import split_ending as _split_ending

EMOJI_CLUSTER = regex.compile(
    r"^(?:\p{Regional_Indicator}{2}|[0-9#*]\uFE0F?\u20E3"
    r"|[\p{Emoji_Presentation}\p{Extended_Pictographic}])",
)
GRAPHEMES = regex.compile(r"\X")
WHITESPACE_RUN = regex.compile(r"[ \t\u00a0\u202f]+")

class EmojiSpacingTool(Tool):
    name = "emoji"
    title = "اصلاح فاصله ایموجی"
    description = "فاصله‌های اضافی (۲+) اطراف ایموجی را به یک فاصله تبدیل می‌کند"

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

            j = i
            while j < count and WHITESPACE_RUN.fullmatch(graphemes[j]):
                j += 1

            touches_emoji = (i > 0 and flags[i - 1]) or (j < count and flags[j])

            if touches_emoji:
                if j - i > 1:
                    keep.append(" ")
                    changes += 1
                else:
                    keep.append(graphemes[i])
            else:
                keep.extend(graphemes[i:j])
            i = j

        return "".join(keep), changes

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        pieces: list[str] = []
        total = 0
        for raw in _iter_lines(text):
            body, ending = _split_ending(raw)
            if body:
                cleaned, changes = self._clean_line(body)
                total += changes
                body = cleaned
            pieces.append(body + ending)

        if total == 0:
            return TransformResult(text, 0)
        return TransformResult("".join(pieces), total, f"{total} فاصله اضافی کنار ایموجی اصلاح شد")

__all__ = ["EMOJI_CLUSTER", "EmojiSpacingTool"]

"""پاک‌سازی فاصله‌های چسبیده به ایموجی.

نسخه ۱۲ از فهرست دستیِ بازه‌های یونیکد استفاده می‌کرد که ناقص و شکننده بود.
اینجا از کتابخانه `regex` و کلاس‌های یونیکد رسمی استفاده می‌شود
(`\\p{Extended_Pictographic}`، `\\p{Regional_Indicator}`) و متن بر اساس
«خوشه گرافیمی» (`\\X`) پیمایش می‌شود؛ بنابراین توالی‌های ZWJ، اصلاح‌گر رنگ پوست،
پرچم‌ها و keycap‌ها همگی یک واحد در نظر گرفته می‌شوند.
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
    description = "فاصله‌های اضافی قبل/بعد ایموجی را حذف می‌کند"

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
        for index, item in enumerate(graphemes):
            is_space = bool(WHITESPACE_RUN.fullmatch(item))
            if not is_space:
                keep.append(item)
                continue

            previous_emoji = flags[index - 1] if index > 0 else False
            following_emoji = flags[index + 1] if index + 1 < len(flags) else False
            has_prev = index > 0 and bool(graphemes[index - 1].strip())
            has_next = index + 1 < len(graphemes) and bool(graphemes[index + 1].strip())

            # فاصله فقط وقتی حذف می‌شود که یک طرفش ایموجی و طرف دیگرش محتوا باشد
            if (previous_emoji or following_emoji) and has_prev and has_next:
                changes += 1
                continue
            keep.append(item)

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

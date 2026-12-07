"""حذف/جایگزینی نویسه‌های نیم‌فاصله و فاصله‌های نامرئی.

نسخه ۱۲ فقط ZWNJ را با فاصله جایگزین می‌کرد. این نسخه:
* جهت جایگزینی را قابل انتخاب می‌کند (فاصله / حذف / باریک).
* فاصله‌های نامرئی دیگر (U+200B, U+200E, U+200F, U+FEFF داخلی) را هم مدیریت می‌کند.
* ZWNJهای پشت‌سرهم را یک‌جا پردازش می‌کند تا متن بدشکل نشود.
* تورفتگی و فاصله‌های دیگر فایل را هرگز تغییر نمی‌دهد.
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path

from ..Core.Config import Config
from ..Core.Tool import Tool, TransformResult

ZWNJ = "\u200c"
ZWJ = "\u200d"
ZWSP = "\u200b"
LRM = "\u200e"
RLM = "\u200f"
WORD_JOINER = "\u2060"
BOM = "\ufeff"
NARROW_SPACE = "\u202f"
# Each match also absorbs *one* adjacent space/tab on either side, so a ZWNJ that
# already sits next to a space never produces a double space. Deeper whitespace
# (code indentation) is never touched.
_ZWNJ_PATTERN = re.compile(rf"([ \t]?){ZWNJ}+([ \t]?)")
_PURE_INVISIBLE = re.compile(f"[{ZWJ}{ZWSP}{WORD_JOINER}{LRM}{RLM}{BOM}]")


class ZwnjMode(StrEnum):
    SPACE = "space"
    REMOVE = "remove"
    NARROW = "narrow"


class ZwnjTool(Tool):
    name = "zwnj"
    title = "حذف نیم‌فاصله"
    description = "ZWNJ و فاصله‌های نامرئی را به فاصله/حذف/فاصله باریک تبدیل می‌کند"

    def __init__(self, config: Config | None = None, *, mode: ZwnjMode = ZwnjMode.SPACE) -> None:
        super().__init__(config)
        self.mode = mode

    def _replacement(self, match: re.Match[str]) -> str:
        if self.mode is ZwnjMode.REMOVE:
            return ""
        text = match.string
        # Look at the characters *outside* the absorbed spaces: if the ZWNJ sits at
        # a line boundary, dropping it is safer than emitting a leading/trailing space.
        previous = text[match.start() - 1] if match.start() > 0 else "\n"
        following = text[match.end()] if match.end() < len(text) else "\n"
        if previous in "\r\n" or following in "\r\n":
            return ""
        return " " if self.mode is ZwnjMode.SPACE else NARROW_SPACE

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        # ۱) نیم‌فاصله: رفتار وابسته به حالت
        #    هیچ فاصله/تورفتگی دیگری در فایل دست‌کاری نمی‌شود.
        found = text.count(ZWNJ)
        if found:
            text = _ZWNJ_PATTERN.sub(self._replacement, text)

        # ۲) چسباننده‌ها و فاصله‌های نامرئی و نشانه‌های جهت: فقط حذف می‌شوند
        removed = len(_PURE_INVISIBLE.findall(text))
        if removed:
            text = _PURE_INVISIBLE.sub("", text)

        total = found + removed
        if total == 0:
            return TransformResult(text, 0)
        return TransformResult(text, total, f"{total} نویسه نامرئی پاک‌سازی شد")


__all__ = ["ZwnjMode", "ZwnjTool"]

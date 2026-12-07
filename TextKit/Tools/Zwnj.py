"""حذف/جایگزینی نویسه‌های نیم‌فاصله و فاصله‌های نامرئی.

نسخه ۱۲ فقط ZWNJ را با فاصله جایگزین می‌کرد. این نسخه:
* جهت جایگزینی را قابل انتخاب می‌کند (فاصله / حذف / باریک).
* فاصله‌های نامرئی دیگر (U+200B, U+200E, U+200F, U+FEFF داخلی) را هم مدیریت می‌کند.
* فاصله دوتاییِ ناشی از جایگزینی را جمع می‌کند تا متن بدشکل نشود.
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
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_ZWNJ_PATTERN = re.compile(ZWNJ)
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
        previous = match.string[match.start() - 1] if match.start() > 0 else ""
        following = match.string[match.end()] if match.end() < len(match.string) else ""
        if self.mode is ZwnjMode.REMOVE:
            return ""
        # اگر نیم‌فاصله کنار فاصله/نشانه است، حذف امن‌تر از تولید فاصله است
        if not previous.strip() or not following.strip():
            return ""
        return " " if self.mode is ZwnjMode.SPACE else NARROW_SPACE

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        # ۱) نیم‌فاصله: رفتار وابسته به حالت
        found = len(_ZWNJ_PATTERN.findall(text))
        if found:
            text = _ZWNJ_PATTERN.sub(self._replacement, text)
            if self.mode is ZwnjMode.SPACE:
                text = _MULTI_SPACE.sub(" ", text)

        # ۲) چسباننده‌ها و فاصله‌های نامرئی و نشانه‌های جهت: فقط حذف می‌شوند
        removed = len(_PURE_INVISIBLE.findall(text))
        if removed:
            text = _PURE_INVISIBLE.sub("", text)

        total = found + removed
        if total == 0:
            return TransformResult(text, 0)
        return TransformResult(text, total, f"{total} نویسه نامرئی پاک‌سازی شد")


__all__ = ["ZwnjMode", "ZwnjTool"]

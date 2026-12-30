"""پاک‌سازی نویسه‌های نامرئی و مدیریت اختیاری نیم‌فاصله.

* حالت PRESERVE (پیش‌فرض): نویسه‌های نامرئی و کنترلی (ZWSP، LRM/RLM،
  Word-Joiner، BOM داخلی) حذف می‌شوند و نیم‌فاصلهٔ فارسی (U+200C) — که بخشی از
  نگارش درست است («می‌کند») — دست‌نخورده می‌ماند.
* حالت‌های SPACE/REMOVE/NARROW اختیاری‌اند: تبدیل نیم‌فاصله به فاصله/حذف/
  فاصلهٔ باریک، برای خطوط پردازشی خاص (سامانه‌هایی که ZWNJ را پشتیبانی نمی‌کنند).
* ZWNJهای پشت‌سرهم یک‌جا پردازش می‌شوند تا متن بدشکل نشود.
* تورفتگی و فاصله‌های دیگر فایل هرگز تغییر نمی‌کند.
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path

from ..Core.Config import Config
from ..Core.Tool import Tool, TransformResult

ZWNJ = "\u200c"
ZWSP = "\u200b"
LRM = "\u200e"
RLM = "\u200f"
WORD_JOINER = "\u2060"
BOM = "\ufeff"
NARROW_SPACE = "\u202f"

_ZWNJ_PATTERN = re.compile(rf"([ \t]?){ZWNJ}+([ \t]?)")
_PURE_INVISIBLE = re.compile(
    f"[{ZWSP}{WORD_JOINER}{LRM}{RLM}{BOM}\u2061-\u2064\u202a-\u202e\u2066-\u2069]"
)

class ZwnjMode(StrEnum):
    PRESERVE = "preserve"
    SPACE = "space"
    REMOVE = "remove"
    NARROW = "narrow"

class ZwnjTool(Tool):
    name = "zwnj"
    title = "پاک‌سازی نویسه‌های نامرئی"
    description = "نویسه‌های نامرئی را حذف می‌کند؛ نیم‌فاصلهٔ فارسی (ZWNJ) را حفظ می‌کند"

    def __init__(self, config: Config | None = None, *, mode: ZwnjMode = ZwnjMode.PRESERVE) -> None:
        super().__init__(config)
        self.mode = ZwnjMode(mode)

    def _replacement(self, match: re.Match[str]) -> str:
        if self.mode is ZwnjMode.REMOVE:
            return " " if match.group(1) and match.group(2) else ""
        text = match.string
        previous = text[match.start() - 1] if match.start() > 0 else "\n"
        following = text[match.end()] if match.end() < len(text) else "\n"
        if previous in "\r\n" or following in "\r\n":
            return ""
        return " " if self.mode is ZwnjMode.SPACE else NARROW_SPACE

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        found = 0
        if self.mode is not ZwnjMode.PRESERVE:
            found = text.count(ZWNJ)
            if found:
                text = _ZWNJ_PATTERN.sub(self._replacement, text)

        removed = len(_PURE_INVISIBLE.findall(text))
        if removed:
            text = _PURE_INVISIBLE.sub("", text)

        total = found + removed
        if total == 0:
            return TransformResult(text, 0)
        return TransformResult(text, total, f"{total} نویسه نامرئی پاک‌سازی شد")

__all__ = ["ZwnjMode", "ZwnjTool"]

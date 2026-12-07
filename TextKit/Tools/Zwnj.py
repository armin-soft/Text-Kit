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
# نکته: ZWJ عمداً در این مجموعه نیست — حذفش توالی‌های ایموجی (مثل 👨‍👩‍👧) را می‌شکند.
_PURE_INVISIBLE = re.compile(f"[{ZWSP}{WORD_JOINER}{LRM}{RLM}{BOM}]")


class ZwnjMode(StrEnum):
    PRESERVE = "preserve"  # پیش‌فرض: نیم‌فاصلهٔ فارسی دست‌نخورده
    SPACE = "space"
    REMOVE = "remove"
    NARROW = "narrow"


class ZwnjTool(Tool):
    name = "zwnj"
    title = "پاک‌سازی نویسه‌های نامرئی"
    description = "نویسه‌های نامرئی را حذف می‌کند؛ نیم‌فاصلهٔ فارسی (ZWNJ) را حفظ می‌کند"

    def __init__(self, config: Config | None = None, *, mode: ZwnjMode = ZwnjMode.PRESERVE) -> None:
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
        # ۱) نیم‌فاصله: فقط در حالت‌های صریح (SPACE/REMOVE/NARROW)
        #    حالت پیش‌فرض PRESERVE نیم‌فاصلهٔ فارسی را دست‌نخورده نگه می‌دارد.
        found = 0
        if self.mode is not ZwnjMode.PRESERVE:
            found = text.count(ZWNJ)
            if found:
                text = _ZWNJ_PATTERN.sub(self._replacement, text)

        # ۲) فاصله‌های نامرئی و نشانه‌های جهت: فقط حذف می‌شوند
        removed = len(_PURE_INVISIBLE.findall(text))
        if removed:
            text = _PURE_INVISIBLE.sub("", text)

        total = found + removed
        if total == 0:
            return TransformResult(text, 0)
        return TransformResult(text, total, f"{total} نویسه نامرئی پاک‌سازی شد")


__all__ = ["ZwnjMode", "ZwnjTool"]

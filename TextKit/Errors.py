"""سلسله‌مراتب خطاهای TextKit.

طراحی: یک ریشه مشترک + خطاهای معنادار، تا لایه‌های CLI/TUI بتوانند
بر اساس نوع خطا رفتار درست (پیام، رنگ، کد خروج) را انتخاب کنند.
"""

from __future__ import annotations


class TextKitError(Exception):
    """ریشه همه خطاهای TextKit."""

    exit_code: int = 1

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        self.message = message
        self.hint = hint
        super().__init__(message)

    @property
    def formatted(self) -> str:
        return f"{self.message}\nراهنما: {self.hint}" if self.hint else self.message


class DecodingError(TextKitError):
    """کدگذاری فایل قابل تشخیص نبود."""

    exit_code = 2


class UnsupportedFileError(TextKitError):
    """نوع فایل پشتیبانی نمی‌شود."""

    exit_code = 3


class ConfigError(TextKitError):
    """خطا در خواندن/اعتبارسنجی پیکربندی."""

    exit_code = 4


class UserAbort(TextKitError):
    """کاربر عملیات را لغو کرد."""

    exit_code = 130


__all__ = [
    "ConfigError",
    "DecodingError",
    "TextKitError",
    "UnsupportedFileError",
    "UserAbort",
]

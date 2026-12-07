"""تشخیص کدگذاری، خواندن و نوشتن اتمیک فایل‌های متنی.

نکته‌های طراحی:
* `charset-normalizer` برای تشخیص کدگذاری (به‌جای آزمون کورکورانه چند کدگذاری).
* نوشتن اتمیک با `os.replace` تا فایل هرگز نیمه‌نوشته نماند.
* حفظ دقیق `\\r\\n` / `\\r` / `\\n` و BOM در نوشتن.
"""

from __future__ import annotations

import codecs
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from charset_normalizer import from_bytes

from ..Errors import DecodingError
from .Config import Config

BINARY_PROBE = b"\x00"
SNIFF_BYTES = 65_536

#: کدگذاری‌های پرکاربرد؛ نتیجه تشخیص آماری فقط در این مجموعه پذیرفته می‌شود
#: تا حدس‌های نادر (مثل cp1006 برای متن عربی) جای cp1256 را نگیرند.
TRUSTED_ENCODINGS: frozenset[str] = frozenset(
    {
        "utf-8",
        "ascii",
        "cp1250",
        "cp1251",
        "cp1252",
        "cp1253",
        "cp1254",
        "cp1255",
        "cp1256",
        "cp1257",
        "cp1258",
        "cp874",
        "iso8859-1",
        "iso8859-2",
        "iso8859-5",
        "iso8859-6",
        "iso8859-7",
        "iso8859-8",
        "iso8859-9",
        "iso8859-15",
        "koi8-r",
        "koi8-u",
        "mac-roman",
        "cp932",
        "shift_jis",
        "euc-jp",
        "euc-kr",
        "cp949",
        "gb2312",
        "gb18030",
        "gbk",
        "big5",
    }
)


@dataclass(frozen=True, slots=True)
class TextFile:
    """محتوای یک فایل متنی + فراداده لازم برای بازنویسی امن."""

    path: Path
    text: str
    encoding: str
    bom: bytes = b""
    newline: str = "\n"

    def with_text(self, new_text: str) -> TextFile:
        return TextFile(
            path=self.path,
            text=new_text,
            encoding=self.encoding,
            bom=self.bom,
            newline=self.newline,
        )


def is_binary(path: Path, *, probe: int = 8192) -> bool:
    """تشخیص دودویی بودن با بررسی بایت صفر در ابتدای فایل."""
    try:
        with path.open("rb") as handle:
            return BINARY_PROBE in handle.read(probe)
    except OSError:
        return True


def detect_newline(text: str) -> str:
    """پرتکرارترین سبک پایان‌خط را برمی‌گرداند."""
    crlf = text.count("\r\n")
    cr = text.count("\r") - crlf
    lf = text.count("\n") - crlf
    return max((("\r\n", crlf), ("\r", cr), ("\n", lf)), key=lambda item: item[1])[0]


def detect_encoding(path: Path, config: Config) -> tuple[str, bytes]:
    """کدگذاری و BOM فایل را تشخیص می‌دهد."""
    with path.open("rb") as handle:
        head = handle.read(SNIFF_BYTES)

    for bom, encoding in (
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ):
        if head.startswith(bom):
            return encoding, bom

    # ۱) خانواده UTF (قطعیت بالا) ۲) تشخیص آماری ۳) کدگذاری‌های قدیمی
    universal = [e for e in config.encodings if e.startswith("utf-")]
    legacy = [e for e in config.encodings if not e.startswith("utf-")]

    for encoding in universal:
        try:
            head.decode(encoding, errors="strict")
        except (UnicodeDecodeError, LookupError):
            continue
        return encoding, b""

    for match in from_bytes(head):
        name = match.encoding or ""
        try:
            canonical = codecs.lookup(name).name
        except LookupError:
            continue
        if canonical not in TRUSTED_ENCODINGS:
            continue
        try:
            head.decode(canonical, errors="strict")
        except UnicodeDecodeError:
            continue
        return canonical, b""

    for encoding in legacy:
        try:
            head.decode(encoding, errors="strict")
        except (UnicodeDecodeError, LookupError):
            continue
        return encoding, b""

    raise DecodingError(
        f"کدگذاری فایل قابل تشخیص نیست: {path}",
        hint="فایل را با --encoding مشخص کنید",
    )


def read_text_file(path: Path, config: Config) -> TextFile:
    """فایل را می‌خواند و خودکار کدگذاری/پایان‌خط/BOM را نگه می‌دارد."""
    encoding, bom = detect_encoding(path, config)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DecodingError(f"خواندن فایل ناموفق بود: {path}", hint=str(exc)) from exc

    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        text = raw.decode(encoding, errors="replace")

    return TextFile(
        path=path,
        text=text,
        encoding=encoding,
        bom=bom,
        newline=detect_newline(text),
    )


def write_text_file(file: TextFile, *, backup: bool = False) -> None:
    """نوشتن اتمیک با حفظ کدگذاری، BOM و سبک پایان‌خط."""
    if backup:
        shutil.copy2(file.path, file.path.with_suffix(file.path.suffix + ".bak"))

    data = file.text.encode(file.encoding, errors="surrogateescape")
    if file.bom and not data.startswith(file.bom):
        data = file.bom + data

    fd, tmp_name = tempfile.mkstemp(
        dir=file.path.parent, prefix=f".{file.path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if file.path.exists():
            shutil.copymode(file.path, tmp_name)
        Path(tmp_name).replace(file.path)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


__all__ = [
    "TextFile",
    "detect_encoding",
    "detect_newline",
    "is_binary",
    "read_text_file",
    "write_text_file",
]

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
        "euc_jp",
        "euc_kr",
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
    mtime_ns: int = 0
    size: int = -1

    def with_text(self, new_text: str) -> TextFile:
        return TextFile(
            path=self.path,
            text=new_text,
            encoding=self.encoding,
            bom=self.bom,
            newline=self.newline,
            mtime_ns=self.mtime_ns,
            size=self.size,
        )

def looks_binary(data: bytes) -> bool:
    """کاوش محتوایی: بایت صفر یا سهم بالای نویسه‌های کنترلی = دودویی.

    UTF-16/32 بدون BOM الگوی بایت صفر منظم دارد و متنی حساب می‌شود؛
    تشخیص دقیق آن در ``detect_encoding`` انجام می‌شود.
    """
    if not data:
        return False
    if data.startswith(
        (codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE, codecs.BOM_UTF8,
         codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
    ):
        return False
    if BINARY_PROBE in data:
        return not _utf16_or_32_pattern(data)
    sample = data[:8192]
    controls = sum(1 for b in sample if b < 0x09 or 0x0E <= b < 0x20 or b == 0x7F)
    return controls / len(sample) > 0.30

def _utf16_or_32_pattern(data: bytes) -> bool:
    sample = data[:4096]
    if len(sample) < 4:
        return False
    for encoding, unit in (("utf-32-le", 4), ("utf-32-be", 4),
                           ("utf-16-le", 2), ("utf-16-be", 2)):
        chunk = sample[: len(sample) - (len(sample) % unit)]
        try:
            decoded = chunk.decode(encoding)
        except UnicodeDecodeError:
            continue
        if not decoded:
            continue
        printable = sum(
            1 for ch in decoded if ch in "\t\r\n " or ch.isprintable()
        )
        controls = sum(1 for ch in decoded if ord(ch) < 0x20 and ch not in "\t\r\n")
        if controls == 0 and printable / len(decoded) > 0.95:
            if unit == 4 and sample.count(0) / len(sample) < 0.5:
                continue
            return True
    return False

def is_binary(path: Path, *, probe: int = 65_536) -> bool:
    """تشخیص دودویی بودن با کاوش ابتدای فایل."""
    with path.open("rb") as handle:
        return looks_binary(handle.read(probe))

def detect_newline(text: str) -> str:
    """پرتکرارترین سبک پایان‌خط را برمی‌گرداند."""
    crlf = text.count("\r\n")
    cr = text.count("\r") - crlf
    lf = text.count("\n") - crlf
    if crlf == cr == lf == 0:
        return "\n"
    return max((("\n", lf), ("\r\n", crlf), ("\r", cr)), key=lambda item: item[1])[0]

def detect_encoding(path: Path, config: Config) -> tuple[str, bytes]:
    """کدگذاری و BOM فایل را تشخیص می‌دهد."""
    with path.open("rb") as handle:
        head = handle.read(max(1024, config.chunk_size))

    for bom, encoding in (
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ):
        if head.startswith(bom):
            return encoding, bom

    if len(config.encodings) == 1:
        return config.encodings[0], b""
    if BINARY_PROBE in head and _utf16_or_32_pattern(head):
        pairs = len(head) // 2
        le = sum(1 for i in range(pairs) if head[2 * i + 1] == 0)
        return ("utf-16-le" if le / max(pairs, 1) > 0.30 else "utf-16-be"), b""

    universal = [e for e in config.encodings if e.startswith("utf-")]
    legacy = [e for e in config.encodings if not e.startswith("utf-")]

    for encoding in universal:
        try:
            codecs.getincrementaldecoder(encoding)(errors="strict").decode(head, final=False)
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
        hint="کدگذاری را با --encoding یا پیکربندی encodings مشخص کنید",
    )

def read_text_file(path: Path, config: Config) -> TextFile:
    """فایل را می‌خواند و خودکار کدگذاری/پایان‌خط/BOM را نگه می‌دارد.

    رمزگشایی سخت‌گیرانه است: بایت نامعتبر هرگز با نویسهٔ جایگزین
    بازنویسی نمی‌شود؛ یا کدگذاری دیگری از پیکربندی جواب می‌دهد یا
    خطای صادقانه (DecodingError) گزارش می‌شود و فایل دست‌نخورده می‌ماند.
    """
    encoding, bom = detect_encoding(path, config)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DecodingError(f"خواندن فایل ناموفق بود: {path}", hint=str(exc)) from exc

    candidates = [encoding, *(e for e in config.encodings if e != encoding)]
    text: str | None = None
    used = encoding
    for candidate in candidates:
        try:
            text = raw.decode(candidate)
            used = candidate
            break
        except (UnicodeDecodeError, LookupError):
            continue
    if text is None:
        raise DecodingError(
            f"رمزگشایی فایل با هیچ کدگذاری پیکربندی‌شده‌ای ممکن نیست: {path}",
            hint="کدگذاری درست را با --encoding مشخص کنید؛ فایل دست‌نخورده ماند",
        )
    if bom and text.startswith("\ufeff"):
        text = text[1:]
    if not bom and used == "utf-8-sig":
        used = "utf-8"
    if not bom and used == "utf-16":
        used = "utf-16-le"
    if not bom and used == "utf-32":
        used = "utf-32-le"
    stat = path.stat()

    return TextFile(
        path=path,
        text=text,
        encoding=used,
        bom=bom,
        newline=detect_newline(text),
        mtime_ns=stat.st_mtime_ns,
        size=stat.st_size,
    )

def write_text_file(file: TextFile, *, backup: bool = False) -> None:
    """نوشتن اتمیک با حفظ کدگذاری، BOM و سبک پایان‌خط."""
    try:
        data = file.text.encode(file.encoding)
    except (UnicodeEncodeError, LookupError) as exc:
        raise DecodingError(
            f"نوشتن با کدگذاری اصلی ({file.encoding}) ممکن نیست: {file.path}",
            hint=f"{exc}؛ فایل دست‌نخورده ماند",
        ) from exc
    if file.bom and not data.startswith(file.bom):
        data = file.bom + data
    if backup:
        shutil.copy2(file.path, file.path.with_name(file.path.name + ".bak"))

    if file.size >= 0:
        current = file.path.stat()
        if current.st_mtime_ns != file.mtime_ns or current.st_size != file.size:
            raise DecodingError(
                f"فایل حین پردازش تغییر کرده است: {file.path}",
                hint="دوباره اجرا کنید؛ فایل دست‌نخورده ماند",
            )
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
        if os.name == "posix":
            dir_fd = os.open(file.path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise

__all__ = [
    "TextFile",
    "detect_encoding",
    "detect_newline",
    "is_binary",
    "looks_binary",
    "read_text_file",
    "write_text_file",
]

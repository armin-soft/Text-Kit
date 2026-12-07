"""قرارداد ابزارها و موتور اجرا.

هر ابزار فقط یک تابع خالص (`transform`) ارائه می‌دهد: متن می‌گیرد، متن و تعداد
تغییرات می‌دهد. هر چیز مربوط به فایل، رمزگذاری، موازی‌سازی، گزارش و رابط کاربری
اینجا و در لایه‌های بیرونی انجام می‌شود — همین موضوع تست‌پذیری را کامل می‌کند.
"""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .Config import Config
from .Io import is_binary, read_text_file, write_text_file
from .Kinds import ALWAYS_TEXT_KINDS, classify, is_known_text
from .Result import FileResult, Outcome, Stats

ProgressCallback = Callable[[FileResult], None]


@dataclass(frozen=True, slots=True)
class TransformResult:
    text: str
    changes: int
    note: str = ""


class Tool(ABC):
    """پایه همه ابزارهای TextKit."""

    name: str = "tool"
    title: str = "ابزار"
    description: str = ""

    def __init__(self, config: Config | None = None) -> None:
        self.config = config or Config()

    # ------------------------------------------------------------------ API
    @abstractmethod
    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        """متن را تبدیل می‌کند و نتیجه + تعداد تغییر را برمی‌گرداند."""

    def accepts(self, path: Path) -> bool:
        """آیا این فایل در محدوده ابزار است؟"""
        return is_known_text(path)

    def describe(self) -> dict[str, object]:
        return {"name": self.name, "title": self.title, "description": self.description}

    # -------------------------------------------------------------- helpers
    def preview(self, text: str, *, lines: int = 6) -> str:
        if not text:
            return ""
        head = text.splitlines()[:lines]
        return "\n".join(head)


def discover_files(roots: Iterable[Path], config: Config, tool: Tool) -> list[Path]:
    """پیمایش مسیرها و برگرداندن فایل‌های قابل پردازش (بدون تکرار)."""
    excluded_dirs = config.excluded_dirs
    excluded_files = config.excluded_files
    found: dict[Path, None] = {}

    for root in roots:
        root = root.expanduser()
        if root.is_file():
            candidates: Iterator[Path] = iter((root,))
        elif root.is_dir():
            candidates = _walk(root, excluded_dirs, config.follow_symlinks)
        else:
            continue

        for file_path in candidates:
            if file_path.name in excluded_files:
                continue
            key = file_path.resolve()
            if key in found:
                continue
            if not tool.accepts(file_path):
                continue
            found[key] = None

    return [p for p in found if p.exists() and p.is_file()]


def _walk(root: Path, excluded_dirs: frozenset[str], follow_symlinks: bool) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_symlinks):
        dirnames[:] = sorted(d for d in dirnames if d not in excluded_dirs)
        base = Path(dirpath)
        for filename in sorted(filenames):
            yield base / filename


def guard_binary(path: Path, tool: Tool) -> bool:
    """آیا این فایل مجاز به پردازش است؟

    ۱) فایل‌های متنی شناخته‌شده: بله.
    ۲) فرمت‌های دودویی شناخته‌شده (تصویر، آرشیو، PDF، فونت…): هرگز.
    ۳) پسوند ناشناخته: با کاوش بایت صفر تصمیم می‌گیریم.
    """
    if is_known_text(path) or tool.name in ALWAYS_TEXT_KINDS:
        return True
    kind = classify(path).kind
    if kind == "binary":
        return False
    return not is_binary(path)


def process_file(path: Path, tool: Tool) -> FileResult:
    """یک فایل را می‌خواند، تبدیل می‌کند و در صورت نیاز می‌نویسد."""
    started = time.perf_counter()
    config = tool.config

    try:
        if not guard_binary(path, tool):
            return FileResult(
                path, Outcome.SKIPPED, message="فایل دودویی", duration_ms=_ms(started)
            )

        source = read_text_file(path, config)
        result = tool.transform(source.text, path)

        if result.changes == 0 or result.text == source.text:
            return FileResult(
                path,
                Outcome.UNCHANGED,
                message="تغییری لازم نبود",
                preview_before=tool.preview(source.text),
                duration_ms=_ms(started),
            )

        if config.dry_run:
            return FileResult(
                path,
                Outcome.CHANGED,
                changes=result.changes,
                message=result.note or f"{result.changes} تغییر (آزمایشی)",
                detail="dry-run",
                preview_before=tool.preview(source.text),
                preview_after=tool.preview(result.text),
                duration_ms=_ms(started),
            )

        write_text_file(source.with_text(result.text), backup=config.backup)
        return FileResult(
            path,
            Outcome.CHANGED,
            changes=result.changes,
            message=result.note or f"{result.changes} تغییر",
            preview_before=tool.preview(source.text),
            preview_after=tool.preview(result.text),
            duration_ms=_ms(started),
        )
    except Exception as exc:
        return FileResult(
            path,
            Outcome.FAILED,
            message="پردازش ناموفق",
            detail=f"{type(exc).__name__}: {exc}",
            duration_ms=_ms(started),
        )


def run_tool(
    tool: Tool,
    roots: Iterable[Path],
    *,
    on_result: ProgressCallback | None = None,
) -> Stats:
    """اجرای موازی ابزار روی همه فایل‌های یافت‌شده."""
    started = time.perf_counter()
    files = discover_files(roots, tool.config, tool)
    stats = Stats()

    workers = min(tool.config.max_workers, max(1, len(files)))
    if workers == 1 or len(files) <= 1:
        for path in files:
            result = process_file(path, tool)
            stats.add(result)
            if on_result:
                on_result(result)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(lambda p: process_file(p, tool), files):
                stats.add(result)
                if on_result:
                    on_result(result)

    stats.duration_ms = _ms(started)
    return stats


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


__all__ = [
    "ProgressCallback",
    "Tool",
    "TransformResult",
    "discover_files",
    "guard_binary",
    "process_file",
    "run_tool",
]

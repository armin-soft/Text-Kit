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
from .Kinds import classify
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

    @abstractmethod
    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        """متن را تبدیل می‌کند و نتیجه + تعداد تغییر را برمی‌گرداند."""

    def accepts(self, path: Path) -> bool:
        """آیا این فایل در محدوده ابزار است؟

        فرمت متنی شناخته‌شده: بله. پسوند دودویی شناخته‌شده: هرگز.
        پسوند ناشناخته/بدون پسوند: با کاوش محتوایی — هر فایل متنی با
        هر فرمت پردازش می‌شود و فایل دودویی رد می‌شود.
        """
        kind = classify(path)
        if kind.is_text:
            return True
        if kind.kind == "binary":
            return False
        if not path.is_file():
            return False
        try:
            return not is_binary(path)
        except OSError:
            return True

    def describe(self) -> dict[str, object]:
        return {"name": self.name, "title": self.title, "description": self.description}

    def preview(self, text: str, *, lines: int = 6) -> str:
        if not text:
            return ""
        head = text.splitlines()[:lines]
        return "\n".join(head)

def discover_files(roots: Iterable[Path], config: Config, tool: Tool) -> list[Path]:
    """پیمایش مسیرها و برگرداندن فایل‌های قابل پردازش (بدون تکرار)."""
    excluded_dirs = {name.lower() for name in config.excluded_dirs}
    excluded_files = {name.lower() for name in config.excluded_files}
    found: dict[Path, None] = {}

    for root in roots:
        root = root.expanduser()
        explicit_file = root.is_file()
        if explicit_file:
            candidates: Iterator[Path] = iter((root,))
        elif root.is_dir():
            candidates = _walk(root, excluded_dirs, config.follow_symlinks)
        else:
            continue

        for file_path in candidates:
            if not explicit_file and (
                file_path.name.lower() in excluded_files
                or _is_excluded_name(file_path.name)
            ):
                continue
            if (
                not config.follow_symlinks
                and file_path != root
                and file_path.is_symlink()
            ):
                continue
            key = file_path.resolve()
            if key in found:
                continue
            if not tool.accepts(file_path):
                continue
            found[key] = None

    return [p for p in found if p.exists() and p.is_file()]

def _is_excluded_name(name: str) -> bool:
    """فایل‌هایی که پردازش خودکارشان خطرناک/بی‌معناست: پشتیبان، minified، source-map."""
    lower = name.lower()
    return lower.endswith((".bak", ".min.js", ".min.css", ".js.map", ".css.map", ".lockb")) or (
        lower.startswith(".") and lower.endswith(".tmp")
    )

def _walk(root: Path, excluded_dirs: set[str], follow_symlinks: bool) -> Iterator[Path]:
    def _onerror(exc: OSError) -> None:
        raise exc

    visited: set[tuple[int, int]] = set()
    for dirpath, dirnames, filenames in os.walk(
        root, followlinks=follow_symlinks, onerror=_onerror
    ):
        if follow_symlinks:
            stat = Path(dirpath).stat()
            identity = (stat.st_dev, stat.st_ino)
            if identity in visited:
                dirnames[:] = []
                continue
            visited.add(identity)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d.lower() not in excluded_dirs
            and (follow_symlinks or not (Path(dirpath) / d).is_symlink())
        )
        base = Path(dirpath)
        for filename in sorted(filenames):
            yield base / filename

def guard_binary(path: Path) -> bool:
    """آیا این فایل مجاز به پردازش است؟

    فرمت دودویی شناخته‌شده هرگز پردازش نمی‌شود. بقیه — حتی پسوند
    متنی شناخته‌شده — با کاوش محتوایی بررسی می‌شوند تا فایل دودویی
    با پسوند متنی (مثلاً تصویر با نام .txt) خراب نشود. UTF-16/32
    الگوی بایت صفر منظم دارد و متنی حساب می‌شود.
    """
    if classify(path).kind == "binary":
        return False
    return not is_binary(path)

class ChainTool(Tool):
    """اجرای زنجیره‌ای چند ابزار در یک پاس خواندن/نوشتن.

    برخلاف اجرای جداگانهٔ هر ابزار روی دیسک، اینجا تبدیل‌ها پشت سر هم
    روی متن در حافظه اعمال و فقط یک بار نوشته می‌شوند؛ پس dry-run
    دقیقاً همان نتیجهٔ اجرای واقعی را نشان می‌دهد و نسخهٔ پشتیبان
    (.bak) همیشه نسخهٔ اصلی است، نه حالت میانی.
    """

    name = "all"
    title = "همه ابزارها"
    description = "اجرای زنجیره‌ای: نیم‌فاصله ← ایموجی ← خط خالی ← کامنت"

    def __init__(self, tools: list[Tool], config: Config | None = None) -> None:
        super().__init__(config or (tools[0].config if tools else Config()))
        self.tools = tools

    def accepts(self, path: Path) -> bool:
        return any(tool.accepts(path) for tool in self.tools)

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        total = 0
        notes: list[str] = []
        current = text
        for tool in self.tools:
            if path is not None and path.exists() and not tool.accepts(path):
                continue
            result = tool.transform(current, path)
            current = result.text
            total += result.changes
            if result.note:
                notes.append(result.note)
        return TransformResult(current, total, " · ".join(notes))

def process_file(path: Path, tool: Tool) -> FileResult:
    """یک فایل را می‌خواند، تبدیل می‌کند و در صورت نیاز می‌نویسد."""
    started = time.perf_counter()
    config = tool.config

    try:
        if not guard_binary(path):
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
                preview_before=tool.preview(source.text, lines=200),
                preview_after=tool.preview(source.text, lines=200),
                duration_ms=_ms(started),
            )

        if config.dry_run:
            return FileResult(
                path,
                Outcome.CHANGED,
                changes=result.changes,
                message=result.note or f"{result.changes} تغییر (آزمایشی)",
                detail="dry-run",
                preview_before=tool.preview(source.text, lines=200),
                preview_after=tool.preview(result.text, lines=200),
                duration_ms=_ms(started),
            )

        write_text_file(source.with_text(result.text), backup=config.backup)
        return FileResult(
            path,
            Outcome.CHANGED,
            changes=result.changes,
            message=result.note or f"{result.changes} تغییر",
            preview_before=tool.preview(source.text, lines=200),
            preview_after=tool.preview(result.text, lines=200),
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
    "ChainTool",
    "ProgressCallback",
    "Tool",
    "TransformResult",
    "discover_files",
    "guard_binary",
    "process_file",
    "run_tool",
]

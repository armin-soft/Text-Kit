"""پیکربندی TextKit — بدون I/O غیرضروری، با `tomllib` استاندارد (3.11+).

پیکربندی به‌صورت TOML از فایل `Text_Kit.toml` خوانده می‌شود (نام‌های قدیمی `TextKit.toml` و `textkit.toml` هم شناخته می‌شوند).
همه فیلدها `frozen` هستند تا در اجرای موازی، وضعیت مشترک تغییر نکند.
"""

from __future__ import annotations

import codecs
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..Errors import ConfigError

CONFIG_FILENAMES = (
    "Text_Kit.toml",
    ".Text_Kit.toml",
    "TextKit.toml",
    ".TextKit.toml",
    "textkit.toml",
    ".textkit.toml",
)

DEFAULT_EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".next",
        ".nuxt",
        ".turbo",
        "dist",
        "build",
        "target",
        "out",
        "coverage",
        ".idea",
        ".vscode",
        "site-packages",
        ".tox",
        ".nox",
        "htmlcov",
        ".terraform",
        ".gradle",
        ".dart_tool",
        ".pub-cache",
        ".stack-work",
        ".cache",
        ".parcel-cache",
        ".svelte-kit",
        ".astro",
        ".vercel",
        ".netlify",
        ".angular",
        "bower_components",
        "Pods",
        "DerivedData",
    }
)

DEFAULT_EXCLUDED_FILES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "uv.lock",
        "poetry.lock",
        "Cargo.lock",
        "go.sum",
        "composer.lock",
        "Pipfile.lock",
        "Gemfile.lock",
        "Podfile.lock",
        "mix.lock",
        "pubspec.lock",
        "deno.lock",
        "flake.lock",
        "bun.lock",
        "bun.lockb",
        "gradle.lockfile",
    }
)

@dataclass(frozen=True, slots=True)
class Config:
    """تنظیمات مشترک همه ابزارها."""

    excluded_dirs: frozenset[str] = DEFAULT_EXCLUDED_DIRS
    excluded_files: frozenset[str] = DEFAULT_EXCLUDED_FILES
    encodings: tuple[str, ...] = ("utf-8", "utf-8-sig", "cp1256", "cp1252", "latin-1")
    workers: int = 0
    chunk_size: int = 65_536
    dry_run: bool = False
    backup: bool = False
    verbose: bool = False
    follow_symlinks: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.encodings, str) or not self.encodings:
            raise ConfigError("encodings باید فهرست غیرخالی از نام کدگذاری‌ها باشد")
        for name in self.encodings:
            try:
                decoded = codecs.getincrementaldecoder(name)(errors="strict").decode(b"a")
            except (LookupError, UnicodeDecodeError) as exc:
                raise ConfigError(f"کدگذاری ناشناخته یا غیرمتنی: {name}") from exc
            if not isinstance(decoded, str):
                raise ConfigError(f"کدگذاری غیرمتنی مجاز نیست: {name}")
        if not 0 <= self.workers <= 256:
            raise ConfigError("workers باید بین 0 و 256 باشد")
        if not 1024 <= self.chunk_size <= 16 * 1024 * 1024:
            raise ConfigError("chunk_size باید بین 1024 و 16777216 باشد")

    @property
    def max_workers(self) -> int:
        import os

        return self.workers if self.workers > 0 else max(1, (os.cpu_count() or 4))

    def merged(self, **overrides: Any) -> Config:
        """نسخه‌ای از پیکربندی با مقادیر جایگزین (فقط کلیدهای موجود)."""
        unknown = sorted(set(overrides) - set(self.__slots__))
        if unknown:
            raise ConfigError(f"کلید ناشناخته در پیکربندی: {', '.join(unknown)}")
        valid: dict[str, Any] = {
            key: value for key, value in overrides.items() if value is not None
        }
        return replace(self, **valid) if valid else self

    def to_dict(self) -> dict[str, object]:
        return {
            "excluded_dirs": sorted(self.excluded_dirs),
            "excluded_files": sorted(self.excluded_files),
            "encodings": list(self.encodings),
            "workers": self.workers,
            "chunk_size": self.chunk_size,
            "dry_run": self.dry_run,
            "backup": self.backup,
            "verbose": self.verbose,
            "follow_symlinks": self.follow_symlinks,
        }

def _coerce(raw: dict[str, object]) -> Config:
    known = set(Config.__slots__)
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ConfigError(
            f"کلید ناشناخته در پیکربندی: {', '.join(unknown)}",
            hint=f"کلیدهای مجاز: {', '.join(sorted(known))}",
        )
    data: dict[str, object] = {}
    for key in ("excluded_dirs", "excluded_files"):
        if key in raw:
            value = raw[key]
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ConfigError(f"پیکربندی {key} باید فهرستی از رشته‌ها باشد")
            defaults = DEFAULT_EXCLUDED_DIRS if key == "excluded_dirs" else DEFAULT_EXCLUDED_FILES
            data[key] = defaults | frozenset(value)
    if "encodings" in raw:
        encodings = raw["encodings"]
        if (
            not isinstance(encodings, list)
            or not encodings
            or not all(isinstance(v, str) and v for v in encodings)
        ):
            raise ConfigError("پیکربندی encodings باید فهرست غیرخالی از نام کدگذاری‌ها باشد")
        for name in encodings:
            try:
                codecs.lookup(str(name))
            except LookupError as exc:
                raise ConfigError(f"کدگذاری ناشناخته در پیکربندی: {name}") from exc
        data["encodings"] = tuple(str(v) for v in encodings)
    for key, minimum, maximum in (("workers", 0, 256), ("chunk_size", 1024, 16 * 1024 * 1024)):
        if key in raw:
            value = raw[key]
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not minimum <= value <= maximum
            ):
                raise ConfigError(
                    f"پیکربندی {key} باید عدد صحیح بین {minimum} و {maximum} باشد"
                )
            data[key] = value
    for key in ("dry_run", "backup", "verbose", "follow_symlinks"):
        if key in raw:
            value = raw[key]
            if not isinstance(value, bool):
                raise ConfigError(f"پیکربندی {key} باید true/false باشد")
            data[key] = value
    return Config(**data)  # type: ignore[arg-type]

def find_config_file(start: Path | None = None) -> Path | None:
    """نزدیک‌ترین فایل پیکربندی را از `start` به سمت بالا جست‌وجو می‌کند."""
    current = (start or Path.cwd()).expanduser().resolve()
    if current.is_file():
        current = current.parent
    for directory in (current, *current.parents):
        for name in CONFIG_FILENAMES:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return None

def load_config(path: Path | None = None, *, search_from: Path | None = None) -> Config:
    """پیکربندی را می‌خواند؛ در نبود فایل، مقادیر پیش‌فرض برمی‌گردد."""
    config_path = path.expanduser() if path else find_config_file(search_from)
    if config_path is None:
        return Config()
    try:
        with config_path.open("rb") as handle:
            payload = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(
            f"خواندن پیکربندی ناموفق بود: {config_path}",
            hint=f"{type(exc).__name__}: {exc}",
        ) from exc

    if "textkit" in payload and len(payload) > 1:
        extra = sorted(set(payload) - {"textkit"})
        raise ConfigError(
            f"کلید ناشناخته در پیکربندی: {', '.join(extra)}",
            hint="همه تنظیمات باید داخل بخش [textkit] باشند",
        )
    section = payload.get("textkit", payload)
    if not isinstance(section, dict):
        raise ConfigError("ساختار فایل پیکربندی معتبر نیست", hint="بخش [textkit] باید جدول باشد")
    return _coerce(section)

__all__ = [
    "CONFIG_FILENAMES",
    "Config",
    "find_config_file",
    "load_config",
]

"""پیکربندی TextKit — بدون I/O غیرضروری، با `tomllib` استاندارد (3.11+).

پیکربندی به‌صورت TOML خوانده می‌شود تا با اکوسیستم `pyproject.toml` هم‌خانواده باشد.
همه فیلدها `frozen` هستند تا در اجرای موازی، وضعیت مشترک تغییر نکند.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..Errors import ConfigError

CONFIG_FILENAMES = ("textkit.toml", ".textkit.toml")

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
    }
)


@dataclass(frozen=True, slots=True)
class Config:
    """تنظیمات مشترک همه ابزارها."""

    excluded_dirs: frozenset[str] = DEFAULT_EXCLUDED_DIRS
    excluded_files: frozenset[str] = DEFAULT_EXCLUDED_FILES
    encodings: tuple[str, ...] = ("utf-8", "utf-8-sig", "cp1256", "cp1252", "latin-1")
    workers: int = 0  # 0 = خودکار بر اساس CPU
    chunk_size: int = 65_536
    dry_run: bool = False
    backup: bool = False
    verbose: bool = False
    follow_symlinks: bool = False

    @property
    def max_workers(self) -> int:
        import os

        return self.workers if self.workers > 0 else max(1, (os.cpu_count() or 4))

    def merged(self, **overrides: Any) -> Config:
        """نسخه‌ای از پیکربندی با مقادیر جایگزین (فقط کلیدهای موجود)."""
        valid: dict[str, Any] = {
            key: value
            for key, value in overrides.items()
            if key in self.__slots__ and value is not None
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
    data: dict[str, object] = {}
    for key in ("excluded_dirs", "excluded_files"):
        if isinstance(value := raw.get(key), list):
            data[key] = frozenset(str(v) for v in value)
    if isinstance(encodings := raw.get("encodings"), list):
        data["encodings"] = tuple(str(v) for v in encodings)
    for key in ("workers", "chunk_size"):
        if isinstance(value := raw.get(key), int):
            data[key] = value
    for key in ("dry_run", "backup", "verbose", "follow_symlinks"):
        if isinstance(value := raw.get(key), bool):
            data[key] = value
    return Config(**data)  # type: ignore[arg-type]


def find_config_file(start: Path | None = None) -> Path | None:
    """نزدیک‌ترین فایل پیکربندی را از `start` به سمت بالا جست‌وجو می‌کند."""
    current = (start or Path.cwd()).resolve()
    for directory in (current, *current.parents):
        for name in CONFIG_FILENAMES:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return None


def load_config(path: Path | None = None, *, search_from: Path | None = None) -> Config:
    """پیکربندی را می‌خواند؛ در نبود فایل، مقادیر پیش‌فرض برمی‌گردد."""
    config_path = path or find_config_file(search_from)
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

#!/usr/bin/env python3
"""حذف نیم‌فاصله و فاصله‌های نامرئی.

راه‌انداز سازگاری با نسخه ۱۲ — همان نام فایل، اما موتور TextKit 1.0.0.
اجرا:  python3 Remove-ZWNJ.py [مسیر…] [گزینه‌ها]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from Text_Kit.Cli import app  # noqa: E402
except ImportError as exc:
    print(f"TextKit dependencies are not installed ({exc}). Run: python Run.py setup")
    raise SystemExit(4) from exc

if any(arg in ("--version", "-V") for arg in sys.argv[1:]):
    from Text_Kit import __version__

    print(f"textkit {__version__}")
    raise SystemExit(0)

if __name__ == "__main__":
    args = sys.argv[1:]
    if not any(
        arg in ("--mode", "-m") or (arg.startswith(("--mode=", "-m")) and len(arg) > 2)
        for arg in args
    ):
        args = ["--mode", "space", *args]
    app(args=["zwnj", *args])

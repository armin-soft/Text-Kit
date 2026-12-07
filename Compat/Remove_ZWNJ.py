#!/usr/bin/env python3
"""حذف نیم‌فاصله و فاصله‌های نامرئی.

راه‌انداز سازگاری با نسخه ۱۲ — همان نام فایل، اما موتور TextKit 13.
اجرا:  python3 Remove-ZWNJ.py [مسیر…] [گزینه‌ها]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from TextKit.Cli import app  # noqa: E402

if __name__ == "__main__":
    app(args=["zwnj", *sys.argv[1:]])

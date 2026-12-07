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
    args = sys.argv[1:]
    if not any(arg in ("--mode", "-m") for arg in args):
        args = ["--mode", "space", *args]  # حفظ رفتار نسخهٔ ۱۲ برای اسکریپت‌های قدیمی
    app(args=["zwnj", *args])

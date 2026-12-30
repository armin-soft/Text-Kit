#!/usr/bin/env python3
"""حذف کامنت کد برای همه فرمت‌های شناخته‌شده.

راه‌انداز سازگاری با نسخه ۱۲ — همان نام فایل، اما موتور TextKit 14.
اجرا:  python3 Comment-Remove.py [مسیر…] [گزینه‌ها]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from TextKit.Cli import app  # noqa: E402

if __name__ == "__main__":
    app(args=["comments", *sys.argv[1:]])

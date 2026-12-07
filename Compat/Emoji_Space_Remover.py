#!/usr/bin/env python3
"""اصلاح فاصله‌های اضافی اطراف ایموجی.

راه‌انداز سازگاری با نسخه ۱۲ — همان نام فایل، اما موتور TextKit 13.
اجرا:  python3 Emoji-Space-Remover.py [مسیر…] [گزینه‌ها]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from TextKit.Cli import app  # noqa: E402

if __name__ == "__main__":
    app(args=["emoji", *sys.argv[1:]])

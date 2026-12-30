"""TextKit — بستهٔ اصلی.

نام بسته `Text_Kit` است (با زیرخط، چون خط تیره در نام ماژول پایتون نمی‌شود) تا `import Text_Kit` در پایتون کار کند؛
اجرا با `python Run.py` است و وابستگی‌ها از `Requirements.txt` نصب می‌شوند.
"""

from __future__ import annotations

from .Core import Config, Outcome, Stats, Tool, load_config, run_tool, tool_names

__version__ = "1.0.0"
__all__ = [
    "Config",
    "Outcome",
    "Stats",
    "Tool",
    "__version__",
    "load_config",
    "run_tool",
    "tool_names",
]

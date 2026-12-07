"""TextKit — بستهٔ اصلی.

نام بسته `TextKit` است (بدون خط تیره) تا `import TextKit` در پایتون کار کند؛
نام توزیع در PyPI/pip برابر `textkit` است و دستور اجرایی آن `textkit` می‌باشد.
"""

from __future__ import annotations

from .Core import Config, Outcome, Stats, Tool, load_config, run_tool, tool_names

__version__ = "13.1.0"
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

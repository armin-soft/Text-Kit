"""TextKit — بستهٔ اصلی.

برای اینکه هم `import TextKit` و هم `import textkit` کار کند، هنگام نصب
نام بسته با --config-settings تغییر می‌کند؛ اما سازگاری ساده‌تر: ماژول
هم‌نام `textkit` در همین پوشه به این بسته اشاره می‌کند.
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

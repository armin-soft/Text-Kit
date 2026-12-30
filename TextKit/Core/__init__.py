"""هسته TextKit: پیکربندی، ورودی/خروجی، انواع فایل، قرارداد ابزار و موتور اجرا."""

from __future__ import annotations

from .Config import Config, find_config_file, load_config
from .Io import TextFile, detect_encoding, is_binary, looks_binary, read_text_file, write_text_file
from .Kinds import (
    classify,
    is_binary_extension,
    is_known_text,
    supported_extensions,
    supported_filenames,
)
from .Registry import create, create_all, create_chain, tool_names
from .Result import FileResult, Outcome, Stats
from .Tool import ChainTool, Tool, TransformResult, discover_files, process_file, run_tool

__all__ = [
    "ChainTool",
    "Config",
    "FileResult",
    "Outcome",
    "Stats",
    "TextFile",
    "Tool",
    "TransformResult",
    "classify",
    "create",
    "create_all",
    "create_chain",
    "detect_encoding",
    "discover_files",
    "find_config_file",
    "is_binary",
    "is_binary_extension",
    "is_known_text",
    "load_config",
    "looks_binary",
    "process_file",
    "read_text_file",
    "run_tool",
    "supported_extensions",
    "supported_filenames",
    "tool_names",
    "write_text_file",
]

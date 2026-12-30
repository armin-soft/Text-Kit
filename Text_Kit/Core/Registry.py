"""رجیستری ابزارها — یک نقطه برای CLI، TUI و تست‌ها."""

from __future__ import annotations

from collections.abc import Callable

from ..Tools.Blank_Lines import BlankLineTool
from ..Tools.Comments import CommentTool
from ..Tools.Emoji import EmojiSpacingTool
from ..Tools.Zwnj import ZwnjTool
from .Config import Config
from .Tool import ChainTool, Tool

ToolFactory = Callable[[Config], Tool]

_FACTORIES: dict[str, ToolFactory] = {
    "zwnj": lambda cfg: ZwnjTool(cfg),
    "emoji": lambda cfg: EmojiSpacingTool(cfg),
    "blank-lines": lambda cfg: BlankLineTool(cfg),
    "comments": lambda cfg: CommentTool(cfg),
}

ALIASES: dict[str, str] = {
    "zwnj-remover": "zwnj",
    "remove-zwnj": "zwnj",
    "emoji-space": "emoji",
    "emoji-space-remover": "emoji",
    "blank": "blank-lines",
    "blank-lines-remover": "blank-lines",
    "lines": "blank-lines",
    "comment": "comments",
    "comment-remover": "comments",
    "comment-remove": "comments",
}

def tool_names() -> list[str]:
    return list(_FACTORIES)

def resolve(name: str) -> str:
    key = name.strip().lower()
    key = ALIASES.get(key, key)
    if key not in _FACTORIES:
        raise ValueError(f"ابزار ناشناخته: {name}")
    return key

def create(name: str, config: Config) -> Tool:
    return _FACTORIES[resolve(name)](config)

def create_all(config: Config) -> list[Tool]:
    return [factory(config) for factory in _FACTORIES.values()]

def create_chain(config: Config) -> ChainTool:
    """همه ابزارها در یک پاس: zwnj ← emoji ← blank-lines ← comments."""
    return ChainTool(create_all(config), config)

__all__ = ["ALIASES", "create", "create_all", "create_chain", "resolve", "tool_names"]

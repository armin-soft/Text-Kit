"""تست‌های دود (Smoke) — سلامت importها و رفتار پایه هر ابزار.

این فایل عمداً کوچک است: هدفش اطمینان از این است که بسته نصب می‌شود،
CLI بالا می‌آید و هر ابزار روی ورودی نمونه درست کار می‌کند.
"""

from __future__ import annotations

from pathlib import Path

import TextKit
from TextKit.Core import Config, create, tool_names
from TextKit.Tools.Blank_Lines import BlankLineTool
from TextKit.Tools.Comments import CommentTool
from TextKit.Tools.Emoji import EmojiSpacingTool
from TextKit.Tools.Zwnj import ZwnjTool


def test_version() -> None:
    assert TextKit.__version__ == "13.1.0"


def test_registry_has_four_tools() -> None:
    assert set(tool_names()) == {"zwnj", "emoji", "blank-lines", "comments"}


def test_create_all() -> None:
    tools = [create(name, Config()) for name in tool_names()]
    assert len(tools) == 4


def test_zwnj_replaces_with_space() -> None:
    result = ZwnjTool().transform("می‌خواهم")
    assert result.changes == 1
    assert result.text == "می خواهم"


def test_emoji_spacing() -> None:
    result = EmojiSpacingTool().transform("سلام 😀 دنیا")
    assert result.changes == 2
    assert result.text == "سلام😀دنیا"


def test_blank_lines_collapse() -> None:
    result = BlankLineTool().transform("a\n\n\n\nb\n", Path("x.txt"))
    assert result.changes >= 1
    assert "\n\n\n" not in result.text


def test_comments_python() -> None:
    from TextKit.Tools.Comments import CommentMode

    source = "x = 1  # comment\n# full line\ny = '# not a comment'\n"
    # حالت پیش‌فرض: فقط کامنت‌های تمام‌خط حذف می‌شوند.
    result = CommentTool().transform(source, Path("x.py"))
    assert "# full line" not in result.text
    assert "x = 1  # comment" in result.text
    assert "'# not a comment'" in result.text
    # حالت ALL: کامنت‌های درون‌خطی هم حذف می‌شوند.
    result_all = CommentTool(mode=CommentMode.ALL).transform(source, Path("x.py"))
    assert "# comment" not in result_all.text
    assert "x = 1" in result_all.text
    assert "'# not a comment'" in result_all.text


def test_cli_help_runs() -> None:
    from typer.testing import CliRunner

    from TextKit.Cli import app

    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "zwnj" in result.output

"""تست‌های دود (Smoke) — سلامت importها و رفتار پایه هر ابزار.

این فایل عمداً کوچک است: هدفش اطمینان از این است که بسته نصب می‌شود،
CLI بالا می‌آید و هر ابزار روی ورودی نمونه درست کار می‌کند.
"""

from __future__ import annotations

from pathlib import Path

import TextKit
from TextKit.Core import Config, create, tool_names
from TextKit.Tools.Blank_Lines import BlankLineTool
from TextKit.Tools.Comments import CommentMode, CommentTool
from TextKit.Tools.Emoji import EmojiSpacingTool
from TextKit.Tools.Zwnj import ZwnjMode, ZwnjTool


def test_version() -> None:
    assert TextKit.__version__ == "13.1.0"


def test_registry_has_four_tools() -> None:
    assert set(tool_names()) == {"zwnj", "emoji", "blank-lines", "comments"}


def test_create_all() -> None:
    tools = [create(name, Config()) for name in tool_names()]
    assert len(tools) == 4


def test_zwnj_preserves_persian_half_space() -> None:
    # پیش‌فرض: نیم‌فاصلهٔ فارسی بخشی از نگارش درست است و حفظ می‌شود
    result = ZwnjTool().transform("می‌خواهم می‌کند")
    assert result.changes == 0
    assert result.text == "می‌خواهم می‌کند"


def test_zwnj_removes_only_invisible_characters() -> None:
    result = ZwnjTool().transform("a\u200bb")  # U+200B ZWSP
    assert result.changes == 1
    assert result.text == "ab"


def test_zwnj_space_mode_is_opt_in() -> None:
    result = ZwnjTool(mode=ZwnjMode.SPACE).transform("می‌خواهم")
    assert result.text == "می خواهم"


def test_emoji_keeps_single_spaces() -> None:
    # فاصلهٔ تکی کنار ایموجی نگارش درست است (کپشن فارسی نباید تغییر کند)
    caption = "سلام 😀 دنیا"
    result = EmojiSpacingTool().transform(caption)
    assert result.changes == 0
    assert result.text == caption


def test_emoji_collapses_extra_spaces() -> None:
    result = EmojiSpacingTool().transform("سلام  😀  دنیا")
    assert result.changes == 2
    assert result.text == "سلام 😀 دنیا"


def test_blank_lines_collapse() -> None:
    result = BlankLineTool().transform("a\n\n\n\nb\n", Path("x.txt"))
    assert result.changes >= 1
    assert "\n\n\n" not in result.text


def test_comments_python() -> None:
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


def test_comments_shell_is_safe() -> None:
    source = "#!/bin/bash\necho ${#v}\necho $#\nx=\"${v#a}\"\n# real comment\necho done\n"
    result = CommentTool().transform(source, Path("x.sh"))
    assert "echo ${#v}" in result.text
    assert "echo $#" in result.text
    assert 'x="${v#a}"' in result.text
    assert "# real comment" not in result.text


def test_cli_help_runs() -> None:
    from typer.testing import CliRunner

    from TextKit.Cli import app

    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "zwnj" in result.output

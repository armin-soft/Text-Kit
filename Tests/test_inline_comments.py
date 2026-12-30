"""حذف کامنت‌های انتهای خط (inline) در حالت پیش‌فرض و حفظ دایرکتیوها."""

from __future__ import annotations

from pathlib import Path

from TextKit.Tools.Comments import CommentMode, CommentTool

def clean(text: str, name: str) -> str:
    return CommentTool().transform(text, Path(name)).text

def test_python_inline_comment_removed_by_default() -> None:
    source = "x = 1  # inline note\ny = 2\n"
    assert clean(source, "x.py") == "x = 1\ny = 2\n"

def test_python_hash_inside_string_is_safe() -> None:
    source = "url = 'http://a/#frag'  # real\ny = '# not a comment'\n"
    result = clean(source, "x.py")
    assert "url = 'http://a/#frag'" in result
    assert "# real" not in result
    assert "y = '# not a comment'" in result

def test_shell_inline_comment_removed_by_default() -> None:
    source = "#!/bin/bash\necho hi  # greet\necho '# keep'  # drop\necho ${#v}\n"
    result = clean(source, "x.sh")
    assert result.startswith("#!/bin/bash\n")
    assert "echo hi" in result
    assert "# greet" not in result
    assert "echo '# keep'" in result
    assert "# drop" not in result
    assert "echo ${#v}" in result

def test_js_inline_and_block_comments_removed() -> None:
    source = "const u = 'http://a/#f'; // note\nlet x = 1; /* block */ let y = 2;\n"
    result = clean(source, "x.js")
    assert "'http://a/#f'" in result
    assert "// note" not in result
    assert "/* block */" not in result
    assert "let y = 2;" in result

def test_functional_directives_are_preserved() -> None:
    source = (
        "x = 1  # noqa: E501\n"
        "y = 2  # type: ignore[arg-type]\n"
        "z = 3  # nosec B105\n"
        "w = 4  # ordinary note\n"
    )
    result = clean(source, "x.py")
    assert "# noqa: E501" in result
    assert "# type: ignore[arg-type]" in result
    assert "# nosec B105" in result
    assert "# ordinary note" not in result

def test_js_directives_are_preserved() -> None:
    source = "// eslint-disable-next-line no-console\nconsole.log(1); // ordinary\n"
    result = clean(source, "x.js")
    assert "// eslint-disable-next-line no-console" in result
    assert "// ordinary" not in result

def test_full_line_mode_is_opt_in() -> None:
    source = "x = 1  # inline\n# full\n"
    result = CommentTool(mode=CommentMode.FULL_LINE).transform(source, Path("x.py")).text
    assert "x = 1  # inline" in result
    assert "# full" not in result

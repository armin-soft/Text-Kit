"""رگرسیون اسکنر کامنت shell — `${#var}` و `$#` نباید کامنت حساب شوند.

از گزارش باگ واقعی الهام گرفته شده است: قبلاً `${#var}` و `$#` در اسکریپت‌های
shell به‌عنوان کامنت تشخیص داده می‌شدند و باقی خط حذف می‌شد؛ نتیجه، خطای نحو
bash روی خروجی ابزار بود. این تست‌ها تضمین می‌کنند آن باگ برنگردد.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from TextKit.Tools.Comments import SHELL, CommentMode, CommentTool, spec_for

SHELL_SAMPLE = Path("sample.sh")


def _bash_n(text: str) -> bool:
    """بررسی نحو متن داده‌شده با `bash -n`."""
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8") as tmp:
        tmp.write(text)
        path = Path(tmp.name)
    try:
        return subprocess.run(["bash", "-n", str(path)], capture_output=True).returncode == 0
    finally:
        path.unlink(missing_ok=True)


def test_sh_suffix_maps_to_shell_spec() -> None:
    assert spec_for(SHELL_SAMPLE) is SHELL
    assert spec_for(Path("x.bash")) is SHELL
    assert spec_for(Path(".bashrc")) is SHELL


def test_param_expansions_are_not_comments() -> None:
    source = "\n".join(
        [
            "#!/bin/bash",
            "v=abc",
            "echo ${#v}",
            "echo $#",
            'x="${v#a}"',
            "echo ${v//a/#b}",
            "y=$(( 1 << 2 ))",
            "echo {#a,b}",
            "# real comment",
            "echo done",
        ]
    )
    result = CommentTool().transform(source, SHELL_SAMPLE)
    cleaned, changes = result.text, result.changes
    for expected in (
        "echo ${#v}",
        "echo $#",
        'x="${v#a}"',
        "echo ${v//a/#b}",
        "y=$(( 1 << 2 ))",
        "echo {#a,b}",
        "echo done",
    ):
        assert expected in cleaned, expected
    assert "# real comment" not in cleaned
    assert changes == 1


def test_full_script_stays_valid_bash_after_strip() -> None:
    source = "\n".join(
        [
            "#!/bin/bash",
            "set -euo pipefail",
            "pad_cell() { local s=\"${1-}\"; printf '%s%*s' \"$s\" $(( 62 - ${#s} )) \"\"; }",
            "rowc()  { local left=$(( (62 - ${#1}) / 2 )); printf '%s\\n' \"$1\"; }",
            "banner() { echo \"$# args for $0\"; }",
            "banner \"$@\"",
            '# ── Header ───────────────────────────────────────────────',
            "banner a b",
        ]
    )
    assert _bash_n(source)
    for mode in (CommentMode.FULL_LINE, CommentMode.ALL):
        cleaned = CommentTool(mode=mode).transform(source, SHELL_SAMPLE).text
        assert "$(( 62 - ${#s} ))" in cleaned
        assert "$(( (62 - ${#1}) / 2 ))" in cleaned
        assert '"$# args for $0"' in cleaned
        assert _bash_n(cleaned)


def test_heredoc_body_is_untouched() -> None:
    source = "#!/bin/bash\ncat <<'EOF'\n# not a comment\n$#\nEOF\necho ok\n"
    result = CommentTool().transform(source, SHELL_SAMPLE)
    assert "# not a comment" in result.text
    assert "$#" in result.text
    assert result.changes == 0


def test_unquoted_heredoc_and_tab_terminator() -> None:
    source = "cat <<-EOF\n  # kept\nEOF\n\techo end\n"
    result = CommentTool().transform(source, SHELL_SAMPLE)
    assert "# kept" in result.text


def test_trailing_comment_removed_in_all_mode() -> None:
    result = CommentTool(mode=CommentMode.ALL).transform(
        "echo ${#v} # trailing\n", SHELL_SAMPLE
    )
    assert result.text == "echo ${#v}\n"
    assert result.changes == 1


def test_hash_at_word_start_is_comment() -> None:
    result = CommentTool(mode=CommentMode.ALL).transform("v=1;# c\n", SHELL_SAMPLE)
    assert result.text.strip() == "v=1;"


def test_hash_after_space_is_comment() -> None:
    result = CommentTool(mode=CommentMode.ALL).transform("echo a # c\n", SHELL_SAMPLE)
    assert result.text.strip() == "echo a"


def test_single_quoted_hash_is_literal() -> None:
    result = CommentTool().transform("echo '# not comment'\necho ok\n", SHELL_SAMPLE)
    assert "'# not comment'" in result.text
    assert result.changes == 0


def test_multiline_double_quote_with_hash_is_literal() -> None:
    source = 'msg="line1\n# still inside quotes"\necho "$msg"\n# real\necho done\n'
    result = CommentTool().transform(source, SHELL_SAMPLE)
    assert "# still inside quotes" in result.text
    assert "# real" not in result.text


def test_shebang_always_kept() -> None:
    source = "#!/usr/bin/env bash\necho hi\n# gone\n"
    cleaned = CommentTool().transform(source, SHELL_SAMPLE).text
    assert cleaned.startswith("#!")


def test_arithmetic_with_hash_stays_valid() -> None:
    source = "n=3\nlen=${#n}\nif [ $(( len > 0 )) -eq 1 ]; then echo \"$len\"; fi\n# comment\n"
    cleaned = CommentTool(mode=CommentMode.ALL).transform(source, SHELL_SAMPLE).text
    assert "${#n}" in cleaned and "$(( len > 0 ))" in cleaned
    assert _bash_n(cleaned)

"""رگرسیون Run.sh — ابزار comments نباید فایل‌های پوسته را خراب کند.

از گزارش باگ واقعی الهام گرفته شده است: قبلاً `${#var}` و `$#` در اسکریپت‌های
shell به‌عنوان کامنت تشخیص داده می‌شدند و باقی خط حذف می‌شد؛ نتیجه، خطای نحو
bash روی خروجی ابزار بود. این تست‌ها تضمین می‌کنند آن باگ برنگردد.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from TextKit.Tools.Comments import SHELL, CommentMode, CommentTool, spec_for

RUN_SH = Path(__file__).resolve().parent.parent / "Run.sh"


def _bash_n(text: str) -> bool:
    """بررسی نحو متن داده‌شده با `bash -n`."""
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8") as tmp:
        tmp.write(text)
        path = Path(tmp.name)
    try:
        return subprocess.run(["bash", "-n", str(path)], capture_output=True).returncode == 0
    finally:
        path.unlink(missing_ok=True)


def test_run_sh_maps_to_shell_spec() -> None:
    assert spec_for(RUN_SH) is SHELL


def test_original_run_sh_is_valid_bash() -> None:
    assert _bash_n(RUN_SH.read_text(encoding="utf-8"))


def test_comments_output_of_run_sh_still_valid_bash() -> None:
    source = RUN_SH.read_text(encoding="utf-8")
    result = CommentTool().transform(source, RUN_SH)
    cleaned, changes = result.text, result.changes
    assert changes > 0  # کامنت‌های واقعی (سرِ فصل‌ها) حذف شده‌اند
    assert cleaned.splitlines()[0].startswith("#!")
    assert _bash_n(cleaned)


def test_comments_output_of_run_sh_mode_all_still_valid_bash() -> None:
    source = RUN_SH.read_text(encoding="utf-8")
    cleaned = CommentTool(mode=CommentMode.ALL).transform(source, RUN_SH).text
    assert "$(( W - ${#s} ))" in cleaned  # طول رشته داخل محاسبات دست‌نخورده
    assert "$(( (W - ${#1}) / 2 ))" in cleaned
    assert _bash_n(cleaned)


def test_shell_param_expansions_are_not_comments() -> None:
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
    result = CommentTool().transform(source, Path("s.sh"))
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


def test_heredoc_body_is_untouched() -> None:
    source = "#!/bin/bash\ncat <<'EOF'\n# not a comment\n$#\nEOF\necho ok\n"
    result = CommentTool().transform(source, Path("s.sh"))
    cleaned, changes = result.text, result.changes
    assert "# not a comment" in cleaned
    assert "$#" in cleaned
    assert changes == 0


def test_trailing_comment_removed_in_all_mode() -> None:
    result = CommentTool(mode=CommentMode.ALL).transform(
        "echo ${#v} # trailing\n", Path("s.sh")
    )
    assert result.text == "echo ${#v}\n"
    assert result.changes == 1


def test_hash_at_word_start_is_comment() -> None:
    result = CommentTool(mode=CommentMode.ALL).transform("v=1;# c\n", Path("s.sh"))
    assert result.text.strip() == "v=1;"


def test_single_quoted_hash_is_literal() -> None:
    result = CommentTool().transform("echo '# not comment'\necho ok\n", Path("s.sh"))
    assert "'# not comment'" in result.text
    assert result.changes == 0

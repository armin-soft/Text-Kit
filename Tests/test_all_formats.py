"""پوشش همهٔ فرمت‌ها: هر پسوند متنی یا کامنت‌دار است یا صریحاً بدون کامنت."""

from __future__ import annotations

from pathlib import Path

import pytest

from TextKit.Core import Config, create_chain
from TextKit.Core.Kinds import (
    BINARY_EXTENSIONS,
    PLAIN_TEXT_EXTENSIONS,
    SPECIAL_FILENAMES,
    TEXT_FILENAMES,
    classify,
)
from TextKit.Core.Tool import process_file
from TextKit.Tools.Blank_Lines import BlankLineTool
from TextKit.Tools.Comments import (
    _LANG_BY_NAME,
    _LANG_BY_SUFFIX,
    NO_COMMENT_EXTENSIONS,
    NO_COMMENT_FILENAMES,
    CommentTool,
    coverage_report,
    spec_for,
)
from TextKit.Tools.Emoji import EmojiSpacingTool
from TextKit.Tools.Zwnj import ZwnjTool

def clean(text: str, name: str) -> str:
    return CommentTool().transform(text, Path(name)).text

def test_every_text_format_is_accounted_for() -> None:
    mapped = set(_LANG_BY_SUFFIX) | {".m"}
    assert mapped | NO_COMMENT_EXTENSIONS == PLAIN_TEXT_EXTENSIONS
    assert not (mapped & NO_COMMENT_EXTENSIONS)
    assert not (PLAIN_TEXT_EXTENSIONS & BINARY_EXTENSIONS)
    names = set(SPECIAL_FILENAMES) | TEXT_FILENAMES
    assert names == set(_LANG_BY_NAME) | NO_COMMENT_FILENAMES
    assert len(PLAIN_TEXT_EXTENSIONS) >= 700
    assert len(mapped) >= 600
    assert len(BINARY_EXTENSIONS) >= 300
    report = coverage_report()
    assert report["extension_count"] == len(mapped)

@pytest.mark.parametrize(
    ("name", "source", "kept"),
    [
        ("x.ex", "# note\nx = 1 # tail\n", "x = 1"),
        ("x.erl", "% note\nf() -> ok.\n", "f() -> ok."),
        ("x.lua", "-- note\n--[[ block ]]\nprint('--keep')\n", "print('--keep')"),
        ("x.sql", "-- note\nselect '--keep'; /* block */\n", "select '--keep';"),
        ("x.hs", "-- note\n{- block {- nested -} still -}\nx = 1\n", "x = 1"),
        ("x.ml", "(* block (* nested *) still *)\nlet x = 1\n", "let x = 1"),
        ("x.jl", "# note\n#= block #= nested =# still =#\nx = 1\n", "x = 1"),
        ("x.nim", "# note\n#[ block #[ nested ]# still ]#\nlet x = 1\n", "let x = 1"),
        ("x.d", "// note\n/+ block /+ nested +/ still +/\nint x;\n", "int x;"),
        ("x.css", "/* note */\na { color: red; }\n", "color: red"),
        ("x.scss", "// note\na { color: red; } // tail\n", "color: red"),
        ("x.html", "<!-- note -->\n<p title=\"<!-- keep -->\">hi</p>\n", "hi"),
        ("x.vue", "<!-- note -->\n<template><p>hi</p></template>\n<script>\n// js note\nlet x = 1;\n</script>\n", "let x = 1;"),
        ("x.ini", "; note\n# note2\nkey=value#keep\n", "key=value#keep"),
        ("x.properties", "# note\n! note2\nkey=value#keep\n", "key=value#keep"),
        ("x.bat", "REM note\necho rem keep\necho hi\n", "echo rem keep"),
        ("x.vb", "' note\nDim x = 1 ' tail\n", "Dim x = 1"),
        ("x.pas", "{ note }\n(* block *)\nbegin end.\n", "begin end."),
        ("x.f90", "! note\nprogram x\nend program\n", "program x"),
        ("x.cob", "*> note\nIDENTIFICATION DIVISION.\n", "IDENTIFICATION"),
        ("x.graphql", "# note\ntype Query { f: String }\n", "type Query"),
        ("x.proto", "// note\nmessage M {}\n", "message M"),
        ("x.sol", "// note\ncontract C {}\n", "contract C"),
        ("x.tf", "# note\n// note2\n/* block */\nresource \"x\" \"y\" {}\n", "resource"),
        ("x.nix", "# note\n{ x = ''keep # inside''; }\n", "keep # inside"),
        ("x.cmake", "# note\n#[[ block ]]\nset(X 1)\n", "set(X 1)"),
        ("x.org", "#+TITLE: keep\n# comment\ntext\n", "#+TITLE: keep"),
        ("x.rst", ".. warning:: keep\n\n.. secret\n\ntext\n", ".. warning:: keep"),
        ("x.adoc", "// comment\nsee http://example.com/path\n", "http://example.com/path"),
        ("x.md", "# Heading keep\n<!-- note -->\ntext\n", "# Heading keep"),
        ("x.erb", "<%# note %>\n<p>hi</p>\n", "<p>hi</p>"),
        ("x.jinja", "{# note #}\n<p>hi</p>\n", "<p>hi</p>"),
        ("x.hbs", "{{!-- note --}}\n<p>hi</p>\n", "<p>hi</p>"),
        ("x.razor", "@* note *@\n<p>hi</p>\n", "<p>hi</p>"),
        ("x.coffee", "# note\n### block ###\nx = 1\n", "x = 1"),
        ("x.gd", "# note\nvar x = 1\n", "var x = 1"),
        ("x.prisma", "// note\nmodel M { id Int }\n", "model M"),
        ("x.typ", "// note\n/* block /* nested */ still */\nHello\n", "Hello"),
        ("x.zig", "// note\nconst x = 1;\n", "const x = 1;"),
        ("x.cr", "# note\nx = 1\n", "x = 1"),
        ("x.gleam", "// note\npub fn main() { Nil }\n", "pub fn main"),
        ("x.dart", "// note\n/* block /* nested */ still */\nvoid main() {}\n", "void main"),
        ("x.kt", "// note\n/* block /* nested */ still */\nfun main() {}\n", "fun main"),
        ("x.swift", "// note\n/* block /* nested */ still */\nlet x = 1\n", "let x = 1"),
    ],
)
def test_comment_families(name: str, source: str, kept: str) -> None:
    result = clean(source, name)
    assert kept in result
    assert "note" not in result
    assert "block" not in result
    assert "still" not in result
    assert "comment" not in result

def test_css_double_slash_is_not_a_comment() -> None:
    result = clean("a { background: url(http://x/y.png); }\n", "x.css")
    assert "http://x/y.png" in result

def test_js_regex_and_division() -> None:
    source = "const r = /a\\/\\/b/; // note\nlet y = a / b / c; // tail\nconst t = `x ${1 /* keep */} y`;\n"
    result = clean(source, "x.js")
    assert r"/a\/\/b/" in result
    assert "a / b / c" in result
    assert "note" not in result and "tail" not in result

def test_rust_raw_lifetime_and_nested() -> None:
    source = (
        "fn f<'a>(x: &'a str) -> &'a str { x } // note\n"
        'let s = r#"keep // inside"#;\n'
        "/* outer /* inner */ still */\nlet y = 1;\n"
    )
    result = clean(source, "x.rs")
    assert "&'a str" in result
    assert 'r#"keep // inside"#' in result
    assert "still" not in result and "note" not in result

def test_go_raw_string_and_cpp_raw() -> None:
    result = clean("s := `keep // inside`\n// note\n", "x.go")
    assert "`keep // inside`" in result and "note" not in result
    result = clean('auto s = R"(keep // inside)"; // note\nint x = 1\'000;\n', "x.cpp")
    assert 'R"(keep // inside)"' in result
    assert "1'000" in result and "note" not in result

def test_csharp_verbatim_and_raw() -> None:
    source = 'var a = @"keep // ""x"""; // note\nvar b = """keep // raw""";\n'
    result = clean(source, "x.cs")
    assert "keep // " in result and "note" not in result

def test_php_attribute_and_heredoc() -> None:
    source = (
        "<?php\n#[Route('/x')] // note\n"
        "$s = <<<EOT\n# keep inside\nEOT;\n# real\n"
    )
    result = clean(source, "x.php")
    assert "#[Route('/x')]" in result
    assert "# keep inside" in result
    assert "# real" not in result and "note" not in result

def test_ruby_and_perl_pod_and_heredoc() -> None:
    source = "=begin\npod text\n=end\nx = 1 # note\ns = <<~EOS\n# keep\nEOS\n"
    result = clean(source, "x.rb")
    assert "pod text" in result
    assert "# keep" in result and "note" not in result
    result = clean("my $x = q{keep # inside}; # note\n", "x.pl")
    assert "q{keep # inside}" in result and "note" not in result

def test_functional_directives_expanded() -> None:
    source = (
        "// eslint-disable-next-line\n"
        "// @ts-expect-error\n"
        "// SPDX-License-Identifier: MIT\n"
        "// ordinary\n"
        "let x = 1;\n"
    )
    result = clean(source, "x.ts")
    assert "eslint-disable" in result
    assert "@ts-expect-error" in result
    assert "SPDX" in result
    assert "ordinary" not in result
    result = clean("{-@ LANGUAGE OverloadedStrings #-}\n{-# LANGUAGE GADTs #-}\nx = 1\n", "x.hs")
    assert "LANGUAGE" in result
    result = clean("select /*+ INDEX(t) */ * from t; -- note\n", "x.sql")
    assert "/*+ INDEX(t) */" in result and "note" not in result
    result = clean("{$IFDEF DEBUG}\nbegin end.\n", "x.pas")
    assert "{$IFDEF DEBUG}" in result

def test_block_comment_does_not_glue_tokens() -> None:
    assert clean("int/**/x;\n", "x.c") == "int x;\n"

def test_no_comment_formats_untouched_by_comment_tool() -> None:
    for name in ("x.json", "x.csv", "x.txt", "x.lock"):
        source = '{"a": 1} // not a comment in json\n'
        assert spec_for(Path(name)) is None
        assert clean(source, name) == source

def test_dotfiles_and_pattern_names() -> None:
    assert spec_for(Path(".gitignore")) is not None
    assert classify(Path(".gitignore")).is_text
    assert spec_for(Path(".env.local")) is not None
    assert spec_for(Path("Dockerfile.dev")) is not None
    assert spec_for(Path("app.dockerfile")) is not None
    assert spec_for(Path("x.blade.php")).name == "Blade"
    result = clean("{{-- note --}}\n<p>hi</p>\n", "x.blade.php")
    assert "note" not in result and "hi" in result

def test_shebang_extensionless() -> None:
    source = "#!/usr/bin/env python3\nx = 1 # note\n"
    result = CommentTool().transform(source, Path("myscript")).text
    assert result.startswith("#!/usr/bin/env python3")
    assert "note" not in result
    source = "#!/bin/bash\necho hi # note\n"
    result = CommentTool().transform(source, Path("myscript")).text
    assert "echo hi" in result and "note" not in result

def test_python_sole_docstring_becomes_pass() -> None:
    source = 'def f():\n    """doc"""\n\ndef g():\n    """doc"""\n    return 1\n'
    result = CommentTool(keep_docstrings=False).transform(source, Path("x.py")).text
    compile(result, "x.py", "exec")
    assert "pass" in result and "doc" not in result

def test_unknown_text_processed_binary_skipped(tmp_path: Path) -> None:
    text_file = tmp_path / "data.xyzunknown"
    text_file.write_text("سلام\u200bدنیا\n", encoding="utf-8")
    result = process_file(text_file, ZwnjTool())
    assert result.outcome.value == "changed"
    assert "\u200b" not in text_file.read_text(encoding="utf-8")

    binary_file = tmp_path / "blob.xyzunknown"
    binary_file.write_bytes(b"\x00\x01\x02\x03" * 100)
    before = binary_file.read_bytes()
    result = process_file(binary_file, ZwnjTool())
    assert result.outcome.value == "skipped"
    assert binary_file.read_bytes() == before

    fake_text = tmp_path / "fake.txt"
    fake_text.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 100)
    before = fake_text.read_bytes()
    result = process_file(fake_text, ZwnjTool())
    assert result.outcome.value == "skipped"
    assert fake_text.read_bytes() == before

def test_crlf_and_bom_preserved(tmp_path: Path) -> None:
    path = tmp_path / "x.py"
    path.write_bytes(b"\xef\xbb\xbfx = 1  # note\r\ny = 2\r\n")
    result = process_file(path, CommentTool())
    assert result.outcome.value == "changed"
    data = path.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in data and b"# note" not in data
    assert data.count(b"\n") == data.count(b"\r\n")

def test_utf16_preserved(tmp_path: Path) -> None:
    path = tmp_path / "x.py"
    path.write_bytes("x = 1  # note\ny = 2\n".encode("utf-16"))
    result = process_file(path, CommentTool())
    assert result.outcome.value == "changed"
    text = path.read_bytes().decode("utf-16")
    assert "note" not in text and "x = 1" in text

def test_invalid_utf8_fails_honestly(tmp_path: Path) -> None:
    path = tmp_path / "x.py"
    path.write_bytes(b"x = 1\n" + b"# " + "سلام".encode() + b"\xff\xfe invalid\n")
    before = path.read_bytes()
    result = process_file(path, CommentTool(Config(encodings=("utf-8",))))
    assert result.outcome.value == "failed"
    assert path.read_bytes() == before

def test_blank_lines_sensitive_formats() -> None:
    source = "a,b\n\n\n1,2\n"
    result = BlankLineTool().transform(source, Path("x.csv"))
    assert result.text == source and result.changes == 0
    assert not BlankLineTool().accepts(Path("x.diff"))

def test_blank_lines_html_pre_nested() -> None:
    source = "<pre>\n<code>\n\n\nkeep\n</code>\n</pre>\n\n\n\ntext\n"
    result = BlankLineTool().transform(source, Path("x.html")).text
    assert "\n\n\nkeep" in result
    assert "\n\n\n\ntext" not in result

def test_chain_all_single_pass_backup_is_original(tmp_path: Path) -> None:
    path = tmp_path / "x.py"
    original = "x = 1  # note\n\n\n\ny = 2\n"
    path.write_text(original, encoding="utf-8")
    tool = create_chain(Config(backup=True))
    result = process_file(path, tool)
    assert result.outcome.value == "changed"
    assert (tmp_path / "x.py.bak").read_text(encoding="utf-8") == original
    cleaned = path.read_text(encoding="utf-8")
    assert "note" not in cleaned and "\n\n\n" not in cleaned

def test_emoji_keycap_and_zwnj_operators() -> None:
    result = EmojiSpacingTool().transform(" ".join(["سلام", "", "1️⃣", "", "دنیا"]))
    assert result.changes == 2
    result = ZwnjTool().transform("a\u2061b\u202ac")
    assert result.text == "abc" and result.changes == 2

def test_config_validation(tmp_path: Path) -> None:
    from TextKit.Core import load_config
    from TextKit.Errors import ConfigError

    bad = tmp_path / "textkit.toml"
    bad.write_text("workers = true\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(bad)
    bad.write_text("unknown_key = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(bad)
    good = tmp_path / "good.toml"
    good.write_text("[textkit]\nworkers = 2\n", encoding="utf-8")
    assert load_config(good).workers == 2

def test_cli_version_and_missing_path() -> None:
    from typer.testing import CliRunner

    from TextKit.Cli import app

    runner = CliRunner()
    assert runner.invoke(app, ["--version"]).exit_code == 0
    assert runner.invoke(app, ["comments", "/nonexistent-textkit-xyz"]).exit_code == 2
    assert runner.invoke(app, ["emoji", "--help"]).exit_code == 0

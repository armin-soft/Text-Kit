"""پوشش پلتفرم‌ها — ویندوز، اندروید، iOS و قاعدهٔ مرزی `#`.

تضمین می‌کند فایل‌های زبان‌های پلتفرم‌های مختلف درست پردازش می‌شوند و
دایرکتیوها/URLها/رشته‌ها به‌اشتباه کامنت حساب نمی‌شوند.
"""

from __future__ import annotations

from pathlib import Path

from TextKit.Tools.Comments import (
    AHK,
    POWERSHELL,
    RUBY,
    SHELL,
    TOML_YAML,
    CommentMode,
    CommentTool,
    spec_for,
)

P = Path


def _run(text: str, name: str) -> object:
    return CommentTool().transform(text, P(name))


def _run_all(text: str, name: str) -> object:
    return CommentTool(mode=CommentMode.ALL).transform(text, P(name))


# ── ویندوز ──────────────────────────────────────────────────────────────────


def test_windows_mapping() -> None:
    assert spec_for(P("app.bat")).name == "Batch"
    assert spec_for(P("setup.cmd")).name == "Batch"
    assert spec_for(P("script.ps1")) is POWERSHELL
    assert spec_for(P("mod.psd1")) is POWERSHELL
    assert spec_for(P("prog.vb")).name == "Visual Basic"
    assert spec_for(P("macro.ahk")) is AHK
    assert spec_for(P("setup.nsi")).name == "Hash(#)"
    assert spec_for(P("backup.reg")).name == "Semicolon(;)"
    assert spec_for(P("install.inf")).name == "Semicolon(;)"


def test_powershell_block_comments_and_strings() -> None:
    source = (
        "#Requires -Version 5\n"
        "<#\n"
        "block note\n"
        "#>\n"
        "Write-Host 'code # inside string'\n"
        "$s = \"double # too\"\n"
        "# real comment\n"
    )
    result = _run(source, "s.ps1")
    assert "#Requires -Version 5" in result.text  # دایرکتیو حفظ می‌شود
    assert "block note" not in result.text and "<#" not in result.text
    assert "'code # inside string'" in result.text
    assert '"double # too"' in result.text
    assert "# real comment" not in result.text


def test_windows_batch() -> None:
    result = _run(":: label comment\nREM upper\nrem lower\necho kept\n", "x.bat")
    assert "comment" not in result.text
    assert "echo kept" in result.text


def test_autohotkey_directives_are_not_comments() -> None:
    # در AHK، `#` دایرکتیو است نه کامنت — قبلاً #SingleInstance حذف می‌شد!
    result = _run("#SingleInstance Force\n#IfWinActive ahk_exe notepad.exe\n; real note\n", "x.ahk")
    assert "#SingleInstance Force" in result.text
    assert "#IfWinActive ahk_exe notepad.exe" in result.text
    assert "; real note" not in result.text
    # `;` فقط پس از فاصله/ابتدای خط کامنت است
    result_all = _run_all("MsgBox kept ; note\n", "x.ahk")
    assert result_all.text.strip() == "MsgBox kept"


def test_windows_inf_reg_iss() -> None:
    result = _run("; setup note\n[Section]\nValue=kept\n", "x.inf")
    assert "; setup note" not in result.text and "Value=kept" in result.text
    result = _run("; reg note\n[HKEY]\\n\"v\"=\"kept\"\n", "x.reg")
    assert "; reg note" not in result.text
    result = _run("; inno note\n[Setup]\nAppName=kept\n", "x.iss")
    assert "; inno note" not in result.text and "AppName=kept" in result.text


# ── اندروید ─────────────────────────────────────────────────────────────────


def test_android_mapping_and_files() -> None:
    assert spec_for(P("Main.java")).name == "C/C++/JS"
    assert spec_for(P("App.kt")).name == "C/C++/JS"
    assert spec_for(P("build.gradle.kts")).name == "C/C++/JS"
    assert spec_for(P("AndroidManifest.xml")).name == "HTML"
    assert spec_for(P("Main.smali")).name == "Hash(#)"
    assert spec_for(P("IFoo.aidl")).name == "C/C++/JS"
    assert spec_for(P("proguard.pro")).name == "Hash(#)"


def test_android_smali_aidl_pro() -> None:
    result = _run("# class note\n.class public LMain;\n", "Main.smali")
    assert ".class public LMain;" in result.text and "class note" not in result.text
    result = _run("/* aidl */\ninterface IFoo;\n", "IFoo.aidl")
    assert "interface IFoo;" in result.text and "aidl */" not in result.text
    result = _run("# proguard note\n-keep class Foo\n", "x.pro")
    assert "-keep class Foo" in result.text and "proguard note" not in result.text


def test_kotlin_and_gradle() -> None:
    result = _run("// kt note\n/* block */\nfun x() = 1\n", "App.kt")
    assert "fun x() = 1" in result.text and "kt note" not in result.text


# ── iOS / مک ────────────────────────────────────────────────────────────────


def test_ios_files() -> None:
    assert spec_for(P("App.swift")).name == "C/C++/JS"
    assert spec_for(P("View.m")).name == "C/C++/JS"
    result = _run("// swift note\nlet x = 1\n", "App.swift")
    assert "let x = 1" in result.text and "swift note" not in result.text


# ── قاعدهٔ مرزی `#` در فایل‌های پیکربندی ────────────────────────────────────


def test_toml_yaml_boundary_and_quotes() -> None:
    assert spec_for(P("app.yaml")) is TOML_YAML
    assert spec_for(P("Cargo.toml")) is TOML_YAML
    source = (
        "# top\n"
        'url = "http://x/#anchor"\n'
        "name = 'a # b'\n"
        "plain = http://y#frag\n"
        "# end\n"
    )
    result = _run(source, "x.toml")
    assert '"http://x/#anchor"' in result.text
    assert "'a # b'" in result.text
    assert "http://y#frag" in result.text
    assert "# top" not in result.text and "# end" not in result.text


def test_properties_value_hash_is_not_comment() -> None:
    result = _run("key=value#notcomment\n# real\nurl=http://a#b\n", "app.properties")
    assert "value#notcomment" in result.text
    assert "http://a#b" in result.text
    assert result.changes == 1


def test_dockerfile_url_hash() -> None:
    result = _run(
        "FROM alpine\nRUN curl http://ex.com/#frag -o f\n# comment\n", "Dockerfile"
    )
    assert "http://ex.com/#frag" in result.text
    assert "# comment" not in result.text


def test_yaml_quoted_hash_colors() -> None:
    result = _run('# note\ncolor: "#fff"\nother: \'#000\'\n', "x.yml")
    assert '"#fff"' in result.text and "'#000'" in result.text
    assert "# note" not in result.text


# ── روبی ────────────────────────────────────────────────────────────────────


def test_ruby_single_quoted_strings() -> None:
    assert spec_for(P("x.rb")) is RUBY
    assert spec_for(P("Gemfile")) is RUBY
    result = _run("puts 'a # b'\n# comment\n", "x.rb")
    assert "'a # b'" in result.text
    assert "# comment" not in result.text


# ── پوسته‌های دیگر ──────────────────────────────────────────────────────────


def test_macos_command_is_shell() -> None:
    assert spec_for(P("x.command")) is SHELL


def test_hash_language_code_without_space_is_kept() -> None:
    # قاعدهٔ مرزی نباید کامنت‌های واقعی وسط واژه را جا بیندازد —
    # در زبان‌های کامنت-محور بدون قاعدهٔ مرزی (مثل روبی) `a#b` کامنت است.
    result = _run_all("x = 1# trailing\n", "x.rb")
    assert result.text.strip() == "x = 1"

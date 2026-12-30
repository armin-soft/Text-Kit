"""حذف کامنت از کد، با احترام کامل به رشته‌ها.

نسخه ۱۲ برای هر زبان یک تابع جدا و طولانی داشت (۳۴KB) و پایتون را با بازسازی
توکن‌ها می‌نوشت که قالب‌بندی فایل را تغییر می‌داد. این نسخه:

* یک اسکنر کاراکتری مشترک + مشخصات هر خانواده زبان (جدول، نه تابع).
* پایتون با `tokenize` + `ast`: فقط بازه‌های کامنت/docstring حذف می‌شوند و
  بقیه بایت‌به‌بایت دست‌نخورده می‌ماند (بدون خرابی قالب‌بندی).
* شبیه‌سازی رشته‌ها: `"`, `'`, `` ` ``, triple-quote، escape، template `${}`،
  رشته‌های خام و f-string.
* `#!` (shebang) و کوکی کدگذاری پایتون هرگز حذف نمی‌شوند.
* حالت پیش‌فرض `ALL` است: کامنت‌های انتهای خط (inline) هم حذف می‌شوند؛
  حالت `FULL_LINE` فقط با انتخاب صریح کاربر فعال می‌شود.
* دایرکتیوهای عملکردی ابزارها (noqa، type: ignore، nosec، eslint-disable،
  @ts-ignore، // ignore:، go:build و مشابه) حذف نمی‌شوند، چون حذفشان
  رفتار لینتر/کامپایلر را تغییر می‌دهد.
* پوسته (bash/sh/zsh/…): `#` تنها وقتی کامنت است که «آغازگر واژه» باشد؛
  `${#var}`، `$#`، `${var#pat}` و بدنهٔ heredoc هرگز کامنت حساب نمی‌شوند.
* پلتفرم‌ها: PowerShell (`<# #>` و `#` و حفظ `#Requires`)، Batch، AutoHotkey
  (کامنت `؛` و حفظ دایرکتیوهای `#`)، Ruby، ویندوز (.inf/.reg/.iss/.nsi) و
  اندروید (.smali/.aidl/.pro).
* قاعدهٔ مرزی: در فایل‌های پیکربندی (yaml/toml/ini/properties/dockerfile و …)
  `#` فقط ابتدای خط یا پس از فاصله کامنت است — `http://x/#anchor` سالم می‌ماند.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ..Core.Config import Config
from ..Core.Tool import Tool, TransformResult

Span = tuple[int, int]

class CommentMode(StrEnum):
    FULL_LINE = "full-line"
    ALL = "all"

@dataclass(frozen=True, slots=True)
class LangSpec:
    name: str
    line_tokens: tuple[str, ...] = ()
    block_tokens: tuple[tuple[str, str], ...] = ()
    strings: tuple[str, ...] = ('"', "'")
    triple_strings: bool = False
    hash_is_comment: bool = False
    nested_blocks: bool = False
    keep_shebang: bool = False
    apostrophe_literal: bool = False
    comment_needs_boundary: bool = False

PYTHON = LangSpec("Python", hash_is_comment=True, triple_strings=True, keep_shebang=True)
C_STYLE = LangSpec(
    "C/C++/JS", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"', "'", "`")
)
HASH = LangSpec(
    "Hash(#)",
    hash_is_comment=True,
    strings=('"', "'"),
    apostrophe_literal=True,
    comment_needs_boundary=True,
)
POWERSHELL = LangSpec(
    "PowerShell", hash_is_comment=True, block_tokens=(("<#", "#>"),), strings=('"', "'")
)
RUBY = LangSpec("Ruby", hash_is_comment=True, strings=('"', "'"))
TOML_YAML = LangSpec(
    "TOML/YAML",
    hash_is_comment=True,
    strings=('"', "'"),
    triple_strings=True,
    comment_needs_boundary=True,
)
AHK = LangSpec("AutoHotkey", line_tokens=(";",), strings=('"',), comment_needs_boundary=True)
SHELL = LangSpec("Shell", hash_is_comment=True, strings=('"', "'"), keep_shebang=True)
HTML = LangSpec("HTML", block_tokens=(("<!--", "-->"),), strings=('"', "'"))
CSS = LangSpec("CSS", block_tokens=(("/*", "*/"),), strings=('"', "'"))
LUA = LangSpec("Lua", line_tokens=("--",), block_tokens=(("--[[", "]]"),), strings=('"', "'"))
SQL = LangSpec("SQL", line_tokens=("--",), block_tokens=(("/*", "*/"),), strings=('"', "'"))
HASKELL = LangSpec("Haskell", line_tokens=("--",), block_tokens=(("{-", "-}"),), nested_blocks=True)
PERCENT = LangSpec("Percent(%)", line_tokens=("%",), strings=('"', "'"))
SEMICOLON = LangSpec("Semicolon(;)", line_tokens=(";",), strings=('"',))
VB = LangSpec("Visual Basic", line_tokens=("'",), strings=('"',))
BATCH = LangSpec("Batch", line_tokens=("::", "rem ", "REM ", "Rem "), strings=('"',))
COBOL = LangSpec("COBOL", line_tokens=("*>",), strings=('"', "'"))
ASM = LangSpec("Assembly", line_tokens=(";", "#"), strings=('"', "'"))
TEX = LangSpec("LaTeX", line_tokens=("%",))
FORTRAN = LangSpec("Fortran", line_tokens=("!",))
PASCAL = LangSpec(
    "Pascal", line_tokens=("//",), block_tokens=(("{", "}"), ("(*", "*)")), strings=("'", '"')
)
ADA = LangSpec("Ada", line_tokens=("--",), strings=('"',))
OCAML = LangSpec("OCaml/F#", block_tokens=(("(*", "*)"),), nested_blocks=True, strings=('"',))
NIX = LangSpec("Nix", hash_is_comment=True, block_tokens=(("/*", "*/"),), strings=('"', "'"))
BAZEL = LangSpec("Bazel/Starlark", hash_is_comment=True, strings=('"', "'"))
RST = LangSpec("reStructuredText", line_tokens=(".. ",), strings=())
ADOC = LangSpec("AsciiDoc", line_tokens=("//",), block_tokens=(("////", "////"),), strings=())

_LANG_BY_SUFFIX: dict[str, LangSpec] = {}
for _suffixes, _spec in (
    ((".py", ".pyw", ".pyi", ".pyx", ".pxd"), PYTHON),
    (
        (
            ".js",
            ".mjs",
            ".cjs",
            ".jsx",
            ".ts",
            ".mts",
            ".cts",
            ".tsx",
            ".aidl",
            ".java",
            ".c",
            ".h",
            ".cc",
            ".cpp",
            ".cxx",
            ".hpp",
            ".hxx",
            ".hh",
            ".cs",
            ".csx",
            ".go",
            ".rs",
            ".swift",
            ".kt",
            ".kts",
            ".scala",
            ".dart",
            ".zig",
            ".d",
            ".v",
            ".vv",
            ".sol",
            ".php",
            ".proto",
            ".groovy",
            ".gvy",
            ".vue",
            ".svelte",
            ".astro",
            ".jsonc",
            ".json5",
            ".gradle",
            ".phtml",
            ".dart",
            ".co",
            ".m",
            ".mm",
            ".thrift",
            ".avro",
            ".capnp",
            ".fbs",
        ),
        C_STYLE,
    ),
    (
        (
            ".pl",
            ".pm",
            ".r",
            ".jl",
            ".cmake",
            ".cfg",
            ".smali",
            ".pro",
            ".service",
            ".desktop",
            ".timer",
            ".conf",
            ".ini",
            ".properties",
            ".env",
            ".tf",
            ".nim",
            ".cr",
            ".coffee",
            ".nsi",
            ".nsh",
            ".graphql",
            ".gql",
            ".tfvars",
            ".hcl",
            ".mk",
            ".mak",
            ".t",
            ".haml",
            ".slim",
            ".pug",
            ".jade",
            ".cjsx",
            ".gqlm",
            ".org",
            ".creole",
            ".textile",
            ".rdoc",
            ".wiki",
            ".config",
            ".editorconfig",
            ".gitignore",
            ".gitattributes",
            ".gitmodules",
            ".npmrc",
            ".babelrc",
            ".eslintrc",
            ".prettierrc",
            ".dockerignore",
            ".in",
            ".rest",
            ".openapi",
            ".raml",
            ".m4",
            ".am",
            ".ac",
            ".pod",
        ),
        HASH,
    ),
    ((".ps1", ".psm1", ".psd1", ".ps1xml"), POWERSHELL),
    ((".rb", ".rake", ".gemspec"), RUBY),
    ((".toml", ".yaml", ".yml"), TOML_YAML),
    ((".ahk", ".ahk2"), AHK),
    (
        (
            ".sh",
            ".bash",
            ".zsh",
            ".ksh",
            ".fish",
            ".csh",
            ".shell",
            ".ash",
            ".dash",
            ".bats",
            ".command",
        ),
        SHELL,
    ),
    (
        (
            ".html",
            ".htm",
            ".xhtml",
            ".xml",
            ".xsd",
            ".xsl",
            ".xslt",
            ".svg",
            ".md",
            ".markdown",
            ".mdx",
            ".vue",
            ".svelte",
            ".atom",
            ".rss",
            ".plist",
            ".nuspec",
            ".manifest",
            ".qmd",
            ".rmd",
            ".mdown",
            ".mkd",
            ".mkdn",
            ".erb",
            ".rmd",
        ),
        HTML,
    ),
    ((".css", ".scss", ".sass", ".less", ".styl"), CSS),
    ((".lua",), LUA),
    ((".sql", ".psql", ".mysql", ".pgsql"), SQL),
    ((".hs", ".lhs", ".dhall"), HASKELL),
    ((".erl", ".hrl", ".ex", ".exs"), PERCENT),
    (
        (
            ".clj",
            ".cljs",
            ".cljc",
            ".edn",
            ".scm",
            ".ss",
            ".rkt",
            ".lisp",
            ".lsp",
            ".el",
            ".asm",
            ".s",
            ".reg",
            ".inf",
            ".iss",
        ),
        SEMICOLON,
    ),
    ((".vb", ".vbs", ".bas"), VB),
    ((".pas", ".pp", ".S", ".s", ".asm"), PASCAL),
    ((".ada", ".adb", ".ads"), ADA),
    ((".ml", ".mli", ".fs", ".fsx", ".fsi"), OCAML),
    ((".nix",), NIX),
    ((".bzl", ".bazel"), BAZEL),
    ((".rst",), RST),
    ((".adoc", ".asciidoc", ".asc"), ADOC),
    ((".bat", ".cmd"), BATCH),
    ((".cob", ".cbl"), COBOL),
    ((".tex", ".latex", ".ltx", ".sty", ".cls", ".bib"), TEX),
    ((".f", ".f90", ".f95", ".f03", ".f08", ".for"), FORTRAN),
):
    for _suffix in _suffixes:
        _LANG_BY_SUFFIX.setdefault(_suffix, _spec)

_LANG_BY_NAME: dict[str, LangSpec] = {
    "justfile": HASH,
    "taskfile": HASH,
    "jenkinsfile": C_STYLE,
    "dockerfile": HASH,
    "containerfile": HASH,
    "makefile": HASH,
    "gnumakefile": HASH,
    ".bashrc": SHELL,
    ".bash_profile": SHELL,
    ".zshrc": SHELL,
    ".zshenv": SHELL,
    ".zprofile": SHELL,
    ".profile": SHELL,
    ".editorconfig": HASH,
    "cmake": HASH,
    "rakefile": RUBY,
    "gemfile": RUBY,
    "vagrantfile": RUBY,
    "brewfile": RUBY,
    "procfile": HASH,
}

_CODING_COOKIE = re.compile(r"^#.*?coding[:=]\s*([-\w.]+)")

def spec_for(path: Path) -> LangSpec | None:
    name = path.name.lower()
    if name in _LANG_BY_NAME:
        return _LANG_BY_NAME[name]
    return _LANG_BY_SUFFIX.get(path.suffix.lower())

def _find_comment_spans_shell(text: str) -> list[Span]:
    """اسکنر مخصوص پوسته.

    در پوسته، `#` تنها وقتی کامنت است که آغازگر یک واژه باشد: ابتدای خط یا
    بعد از فاصله/تب/`;`/`|`/`&`/`(`/`)`. بنابراین `$#` و `${#var}` کامنت نیستند
    و `${…}` همیشه تا `}` تطبیقی لفظی است (`${var#pat}` امن می‌ماند). نقل‌قولهای
    تکی/دوتایی، `` ` `` و `$(( ))` به‌صورت لفظی پیمایش می‌شوند و بدنهٔ heredoc
    (تا خط terminator) کلاً دست‌نخورده است.
    """
    spans: list[Span] = []
    stack: list[str] = []
    pending_heredocs: list[str] = []
    active_heredoc: str | None = None
    prev = ""
    i, n = 0, len(text)

    while i < n:
        ch = text[i]
        top = stack[-1] if stack else ""

        if active_heredoc is not None:
            line_end = text.find("\n", i)
            line = text[i:] if line_end == -1 else text[i:line_end]
            candidate = line.rstrip("\r")
            if candidate == active_heredoc or candidate.lstrip("\t") == active_heredoc:
                active_heredoc = pending_heredocs.pop(0) if pending_heredocs else None
            i = n if line_end == -1 else line_end + 1
            prev = ""
            continue

        if top == "'":
            if ch == "'":
                stack.pop()
                prev = ch
            i += 1
            continue

        if top == '"':
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                stack.pop()
                prev = ch
                i += 1
                continue
            if text.startswith(("${", "$("), i):
                stack.append(text[i : i + 2])
                i += 2
                continue
            if ch == "`":
                stack.append("`")
                i += 1
                continue
            prev = "" if ch == "\n" else ch
            i += 1
            continue

        if top == "`":
            if ch == "`":
                stack.pop()
                prev = ch
            i += 1
            continue

        if ch == "\\":
            nxt = text[i + 1] if i + 1 < n else ""
            prev = "" if nxt in ("", "\n") else nxt
            i += 2
            continue
        if ch == "\n":
            prev = ""
            i += 1
            if pending_heredocs and active_heredoc is None:
                active_heredoc = pending_heredocs.pop(0)
            continue

        if ch == "#" and top != "${" and prev in ("", " ", "\t", ";", "|", "&", "(", ")"):
            line_end = text.find("\n", i)
            end = n if line_end == -1 else line_end
            spans.append((i, end))
            i = end
            prev = ""
            continue

        if ch == "'":
            stack.append("'")
            i += 1
            continue
        if ch == '"':
            stack.append('"')
            i += 1
            continue
        if ch == "`":
            stack.append("`")
            i += 1
            continue

        if text.startswith("$((", i):
            depth = 2
            j = i + 3
            while j < n and depth:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                j += 1
            i = j
            prev = ")"
            continue

        if text.startswith(("${", "$("), i):
            stack.append(text[i : i + 2])
            i += 2
            continue

        if ch == "$":
            prev = "$"
            i += 1
            continue

        if ch == "(":
            stack.append("(")
            prev = "("
            i += 1
            continue
        if ch == ")" and top in ("(", "$("):
            stack.pop()
            prev = ")"
            i += 1
            continue
        if ch == "}" and top == "${":
            stack.pop()
            prev = "}"
            i += 1
            continue

        if ch == "<" and top in ("", "$(") and text.startswith("<<", i):
            if text.startswith("<<<", i):
                prev = "<"
                i += 3
                continue
            j = i + 2
            if j < n and text[j] == "-":
                j += 1
            while j < n and text[j] in " \t":
                j += 1
            term = ""
            if j < n and text[j] in "'\"\\":
                close = text.find(text[j], j + 1)
                if close != -1:
                    term = text[j + 1 : close]
                    i = close + 1
                    prev = text[j]
            else:
                k = j
                while k < n and (text[k].isalnum() or text[k] in "_.-"):
                    k += 1
                if k > j:
                    term = text[j:k]
                    i = k
                    prev = text[k - 1]
            if term:
                pending_heredocs.append(term)
                continue
            prev = "<"
            i += 2
            continue

        prev = ch
        i += 1

    return spans

def find_comment_spans(text: str, spec: LangSpec) -> list[Span]:
    """بازه‌های کامنت را پیدا می‌کند و رشته‌ها را نادیده می‌گیرد.

    قاعدهٔ مرزی: اگر spec.comment_needs_boundary باشد، توکن کامنت (# یا ;)
    فقط در ابتدای خط یا پس از فاصله/تب کامنت است — نه داخل یک واژه یا URL
    (مثل `http://x/#anchor` یا `#fff`).
    """
    if spec is SHELL:
        return _find_comment_spans_shell(text)
    spans: list[Span] = []
    prev = ""
    boundary = ("", " ", "\t")
    i, n = 0, len(text)

    while i < n:
        char = text[i]
        if char == "\n":
            prev = ""
            i += 1
            continue

        at_boundary = prev in boundary
        if char in spec.strings and (char != "'" or not spec.apostrophe_literal):
            i = _skip_string(text, i, spec)
            prev = text[i - 1] if i > 0 else ""
            continue

        if spec.hash_is_comment and char == "#" and (
            not spec.comment_needs_boundary or at_boundary
        ):
            end = text.find("\n", i)
            end = n if end == -1 else end
            spans.append((i, end))
            i = end
            continue

        matched = False
        for opener, closer in spec.block_tokens:
            if text.startswith(opener, i):
                end = _find_block_end(text, i, opener, closer, spec.nested_blocks)
                spans.append((i, end))
                i = end
                prev = closer[-1]
                matched = True
                break
        if matched:
            continue

        for token in spec.line_tokens:
            if text.startswith(token, i) and (
                not spec.comment_needs_boundary or at_boundary
            ):
                end = text.find("\n", i)
                end = n if end == -1 else end
                spans.append((i, end))
                i = end
                matched = True
                break
        if matched:
            continue

        prev = char
        i += 1

    return spans

def _find_block_end(text: str, start: int, opener: str, closer: str, nested: bool) -> int:
    depth = 1
    cursor = start + len(opener)
    while cursor < len(text):
        if nested and text.startswith(opener, cursor):
            depth += 1
            cursor += len(opener)
            continue
        if text.startswith(closer, cursor):
            depth -= 1
            cursor += len(closer)
            if depth == 0:
                return cursor
            continue
        cursor += 1
    return len(text)

def _skip_string(text: str, start: int, spec: LangSpec) -> int:
    quote = text[start]
    if quote == "'" and spec.apostrophe_literal:
        return start + 1

    triple = quote * 3
    if spec.triple_strings and text.startswith(triple, start):
        end = text.find(triple, start + 3)
        return len(text) if end == -1 else end + 3

    cursor = start + 1
    while cursor < len(text):
        char = text[cursor]
        if char == "\\":
            cursor += 2
            continue
        if char == quote:
            return cursor + 1
        if char == "\n" and quote != "`":
            return cursor
        if quote == "`" and char == "$" and text.startswith("${", cursor):
            cursor = _skip_template_expr(text, cursor + 2)
            continue
        cursor += 1
    return len(text)

def _skip_template_expr(text: str, start: int) -> int:
    depth = 1
    cursor = start
    while cursor < len(text) and depth > 0:
        char = text[cursor]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        elif char in "\"'`":
            cursor = _skip_string(text, cursor, C_STYLE) - 1
        cursor += 1
    return cursor

def _line_index(text: str) -> list[int]:
    starts = [0]
    for match in re.finditer("\n", text):
        starts.append(match.end())
    return starts

def _locate(line_starts: list[int], offset: int) -> tuple[int, int]:
    low, high = 0, len(line_starts) - 1
    while low < high:
        mid = (low + high + 1) // 2
        if line_starts[mid] <= offset:
            low = mid
        else:
            high = mid - 1
    return low, offset - line_starts[low]

def apply_spans(
    text: str,
    spans: list[Span],
    *,
    mode: CommentMode,
    drop_empty_lines: bool,
    protected_lines: frozenset[int] = frozenset(),
) -> tuple[str, int]:
    """بازه‌های کامنت را حذف می‌کند، با پشتیبانی کامل از کامنت‌های چندخطی."""
    if not spans:
        return text, 0

    line_starts = _line_index(text)
    bodies: list[str] = []
    endings: list[str] = []
    for start in line_starts:
        raw = text[start:].split("\n", 1)[0]
        bodies.append(raw)
        endings.append("\n" if start + len(raw) < len(text) else "")

    drop: set[int] = set()
    cuts: dict[int, list[tuple[int, int]]] = {}

    for span_start, span_end in spans:
        first_row, first_col = _locate(line_starts, span_start)
        last_row, last_col = _locate(line_starts, span_end)

        for row in range(first_row, last_row + 1):
            if row in protected_lines:
                continue
            body = bodies[row]
            low = 0 if row > first_row else first_col
            high = len(body) if row < last_row else min(last_col, len(body))
            if high < low:
                continue

            keeps_before = body[:low].strip()
            keeps_after = body[high:].strip()

            if not keeps_before and not keeps_after:
                if drop_empty_lines:
                    drop.add(row)
                else:
                    cuts.setdefault(row, []).append((0, len(body)))
                continue

            if mode is CommentMode.ALL:
                cuts.setdefault(row, []).append((low, high))

    if not drop and not cuts:
        return text, 0

    out: list[str] = []
    changes = 0
    for row, body in enumerate(bodies):
        if row in drop:
            changes += 1
            continue
        if row in cuts:
            updated = body
            for low, high in sorted(cuts[row], reverse=True):
                updated = updated[:low] + updated[high:]
                changes += 1
            updated = updated.rstrip()
            if not updated.strip() and drop_empty_lines:
                changes += 1
                continue
            out.append(updated + endings[row])
            continue
        out.append(body + endings[row])

    return "".join(out), changes

def strip_python(
    text: str, *, keep_docstrings: bool, drop_empty_lines: bool, mode: CommentMode
) -> tuple[str, int]:
    """مسیر ویژه پایتون: توکن‌محور و بدون دست‌زدن به بقیه متن."""
    spans: list[Span] = []
    protected: set[int] = set()

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return apply_spans(
            text,
            _drop_directive_spans(text, find_comment_spans(text, PYTHON)),
            mode=mode,
            drop_empty_lines=drop_empty_lines,
            protected_lines=frozenset(_header_lines_fallback(text)),
        )

    lines = text.splitlines(keepends=True)
    for index in range(min(2, len(lines))):
        stripped = lines[index].lstrip()
        if stripped.startswith("#!") or _CODING_COOKIE.match(stripped):
            protected.add(index)

    for token in tokens:
        if token.type == tokenize.COMMENT:
            start = _offset(text, lines, token.start)
            end = _offset(text, lines, token.end)
            spans.append((start, end))

    if not keep_docstrings:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    start = _offset(text, lines, (node.lineno, node.col_offset))
                    end_line = getattr(node, "end_lineno", node.lineno)
                    end_col = getattr(node, "end_col_offset", 0)
                    end = _offset(text, lines, (end_line, end_col))
                    spans.append((start, end))

    return apply_spans(
        text,
        _drop_directive_spans(text, sorted(set(spans))),
        mode=mode,
        drop_empty_lines=drop_empty_lines,
        protected_lines=frozenset(protected),
    )

_DIRECTIVE_RE = re.compile(
    r"^(?:"
    r"noqa\b|nosec\b|nosemgrep\b|type:\s*ignore\b|pragma:|fmt:|yapf:|isort:|"
    r"mypy:|pyright:|pylint:|flake8:|ruff:|coverage:|cspell:|spellchecker:|"
    r"eslint-(?:disable|enable)\b|@ts-(?:ignore|expect-error|nocheck)\b|"
    r"prettier-ignore\b|stylelint-(?:disable|enable)\b|tslint:(?:disable|enable)\b|"
    r"ignore:|ignore_for_file:|go:(?:generate|build|embed|linkname)\b|\+build\b|"
    r"export\s+[A-Z_]|shellcheck\b|clang-format\s+(?:off|on)\b|NOLINT\b|"
    r"IWYU\s+pragma\b|cppcheck-suppress\b|rubocop:(?:disable|enable)\b|"
    r"frozen_string_literal:|shareable_constant_value:|"
    r"swiftlint:(?:disable|enable)\b|ktlint-(?:disable|enable)\b|"
    r"phpstan-ignore\b|psalm-suppress\b|"
    r"Code generated\b.*\bDO NOT EDIT\b"
    r")",
    re.IGNORECASE,
)
_COMMENT_PREFIX_RE = re.compile(r"^[\s#/*;%\-<!]+")

def is_functional_directive(comment_text: str) -> bool:
    """آیا این کامنت دایرکتیو عملکردی ابزارهاست و باید بماند؟"""
    body = _COMMENT_PREFIX_RE.sub("", comment_text, count=1)
    return bool(_DIRECTIVE_RE.match(body))

def _drop_directive_spans(text: str, spans: list[Span]) -> list[Span]:
    return [span for span in spans if not is_functional_directive(text[span[0] : span[1]])]

_TS_DIRECTIVE = re.compile(r"\s*///\s*<(?:reference|amd-module|amd-dependency|lib-reference)\b")
_TS_SUFFIXES = frozenset({".ts", ".tsx", ".mts", ".cts"})
_PS_SUFFIXES = frozenset({".ps1", ".psm1", ".psd1"})

def _protected_directive_lines(text: str, path: Path | None) -> frozenset[int]:
    """خطوطی که ظاهر کامنت دارند اما حذفشان کد را می‌شکند."""
    lines = text.splitlines()
    protected: set[int] = set()

    if lines and lines[0].startswith("#!"):
        protected.add(0)

    if path is not None and path.suffix.lower() in _TS_SUFFIXES:
        for index, line in enumerate(lines):
            if _TS_DIRECTIVE.match(line):
                protected.add(index)

    if path is not None and path.suffix.lower() in _PS_SUFFIXES:
        for index, line in enumerate(lines):
            if line.lstrip().lower().startswith("#requires"):
                protected.add(index)

    return frozenset(protected)

def _header_lines_fallback(text: str) -> list[int]:
    protected: list[int] = []
    for index, line in enumerate(text.splitlines()[:2]):
        stripped = line.lstrip()
        if stripped.startswith("#!") or _CODING_COOKIE.match(stripped):
            protected.append(index)
    return protected

def _offset(text: str, lines: list[str], position: tuple[int, int]) -> int:
    row, col = position
    if row <= 0:
        return 0
    base = sum(len(line) for line in lines[: row - 1])
    return min(base + col, len(text))

class CommentTool(Tool):
    name = "comments"
    title = "حذف کامنت"
    description = "کامنت‌های کد را برای ۳۰+ زبان به‌صورت امن حذف می‌کند"

    def __init__(
        self,
        config: Config | None = None,
        *,
        mode: CommentMode = CommentMode.ALL,
        keep_docstrings: bool = True,
        drop_empty_lines: bool = True,
    ) -> None:
        super().__init__(config)
        self.mode = mode
        self.keep_docstrings = keep_docstrings
        self.drop_empty_lines = drop_empty_lines

    def accepts(self, path: Path) -> bool:
        return spec_for(path) is not None

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        spec = spec_for(path) if path else None
        if spec is None:
            return TransformResult(text, 0, "زبان پشتیبانی نمی‌شود")

        if spec is PYTHON:
            cleaned, changes = strip_python(
                text,
                keep_docstrings=self.keep_docstrings,
                drop_empty_lines=self.drop_empty_lines,
                mode=self.mode,
            )
        else:
            cleaned, changes = apply_spans(
                text,
                _drop_directive_spans(text, find_comment_spans(text, spec)),
                mode=self.mode,
                drop_empty_lines=self.drop_empty_lines,
                protected_lines=_protected_directive_lines(text, path),
            )

        if changes == 0:
            return TransformResult(text, 0)
        return TransformResult(cleaned, changes, f"{changes} کامنت حذف شد ({spec.name})")

def coverage_report() -> dict[str, object]:
    """گزارش پوشش: کدام پسوندها کامنت‌شان پشتیبانی می‌شود و کدام نه."""
    from ..Core.Kinds import PLAIN_TEXT_EXTENSIONS

    supported = {ext for ext, spec in _LANG_BY_SUFFIX.items() if spec is not None}
    text_only = sorted(PLAIN_TEXT_EXTENSIONS - supported)
    return {
        "language_families": sorted({spec.name for spec in _LANG_BY_SUFFIX.values()}),
        "extension_count": len(_LANG_BY_SUFFIX),
        "special_names": sorted(_LANG_BY_NAME),
        "comment_aware": sorted(supported),
        "text_only": text_only,
    }

def supported_languages() -> list[str]:
    return sorted(
        {spec.name for spec in _LANG_BY_SUFFIX.values()} | {s.name for s in _LANG_BY_NAME.values()}
    )

__all__ = [
    "CommentMode",
    "CommentTool",
    "SHELL",
    "POWERSHELL",
    "RUBY",
    "TOML_YAML",
    "AHK",
    "LangSpec",
    "apply_spans",
    "find_comment_spans",
    "spec_for",
    "strip_python",
    "supported_languages",
]

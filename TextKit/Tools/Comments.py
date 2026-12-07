"""حذف کامنت از کد، با احترام کامل به رشته‌ها.

نسخه ۱۲ برای هر زبان یک تابع جدا و طولانی داشت (۳۴KB) و پایتون را با بازسازی
توکن‌ها می‌نوشت که قالب‌بندی فایل را تغییر می‌داد. این نسخه:

* یک اسکنر کاراکتری مشترک + مشخصات هر خانواده زبان (جدول، نه تابع).
* پایتون با `tokenize` + `ast`: فقط بازه‌های کامنت/docstring حذف می‌شوند و
  بقیه بایت‌به‌بایت دست‌نخورده می‌ماند (بدون خرابی قالب‌بندی).
* شبیه‌سازی رشته‌ها: `"`, `'`, `` ` ``, triple-quote، escape، template `${}`،
  رشته‌های خام و f-string.
* `#!` (shebang) و کوکی کدگذاری پایتون هرگز حذف نمی‌شوند.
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
    FULL_LINE = "full-line"  # فقط خطوطی که کامنت خالص‌اند
    ALL = "all"  # کامنت‌های انتهای خط هم حذف شوند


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


PYTHON = LangSpec("Python", hash_is_comment=True, triple_strings=True, keep_shebang=True)
C_STYLE = LangSpec(
    "C/C++/JS", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"', "'", "`")
)
HASH = LangSpec("Hash(#)", hash_is_comment=True, strings=('"', "'"))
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
            ".rb",
            ".rake",
            ".gemspec",
            ".pl",
            ".pm",
            ".r",
            ".jl",
            ".sh",
            ".bash",
            ".zsh",
            ".fish",
            ".ksh",
            ".csh",
            ".ahk",
            ".cmake",
            ".yaml",
            ".yml",
            ".toml",
            ".cfg",
            ".conf",
            ".ini",
            ".properties",
            ".env",
            ".tf",
            ".nim",
            ".cr",
            ".ps1",
            ".psm1",
            ".psd1",
            ".coffee",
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
    ".bashrc": HASH,
    ".zshrc": HASH,
    ".profile": HASH,
    ".editorconfig": HASH,
    "cmake": HASH,
    "rakefile": HASH,
    "gemfile": HASH,
    "vagrantfile": HASH,
    "brewfile": HASH,
    "procfile": HASH,
}

_CODING_COOKIE = re.compile(r"^#.*?coding[:=]\s*([-\w.]+)")


def spec_for(path: Path) -> LangSpec | None:
    name = path.name.lower()
    if name in _LANG_BY_NAME:
        return _LANG_BY_NAME[name]
    return _LANG_BY_SUFFIX.get(path.suffix.lower())


def find_comment_spans(text: str, spec: LangSpec) -> list[Span]:
    """بازه‌های کامنت را پیدا می‌کند و رشته‌ها را نادیده می‌گیرد."""
    spans: list[Span] = []
    i, n = 0, len(text)

    while i < n:
        char = text[i]

        if char in spec.strings and (char != "'" or not spec.hash_is_comment):
            i = _skip_string(text, i, spec)
            continue

        if spec.hash_is_comment and char == "#":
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
                matched = True
                break
        if matched:
            continue

        for token in spec.line_tokens:
            if text.startswith(token, i):
                end = text.find("\n", i)
                end = n if end == -1 else end
                spans.append((i, end))
                i = end
                matched = True
                break
        if matched:
            continue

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
    if quote == "'" and spec.hash_is_comment:
        # در زبان‌های #محور، ' معمولاً آپاستروف است نه شروع رشته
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
                # خط کاملاً داخل کامنت است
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
            find_comment_spans(text, PYTHON),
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
        sorted(set(spans)),
        mode=mode,
        drop_empty_lines=drop_empty_lines,
        protected_lines=frozenset(protected),
    )


# Directives that are *not* ordinary comments: deleting them breaks the build.
_TS_DIRECTIVE = re.compile(r"\s*///\s*<(?:reference|amd-module|amd-dependency|lib-reference)\b")
_TS_SUFFIXES = frozenset({".ts", ".tsx", ".mts", ".cts"})


def _protected_directive_lines(text: str, path: Path | None) -> frozenset[int]:
    """خطوطی که ظاهر کامنت دارند اما حذفشان کد را می‌شکند."""
    lines = text.splitlines()
    protected: set[int] = set()

    # shebang باید اولین خط اسکریپت بماند (bash/sh/python/node/…)
    if lines and lines[0].startswith("#!"):
        protected.add(0)

    # دستورهای کامپایل TypeScript (مثل next-env.d.ts) کامنت معمولی نیستند
    if path is not None and path.suffix.lower() in _TS_SUFFIXES:
        for index, line in enumerate(lines):
            if _TS_DIRECTIVE.match(line):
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
        mode: CommentMode = CommentMode.FULL_LINE,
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
                find_comment_spans(text, spec),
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
    "LangSpec",
    "apply_spans",
    "find_comment_spans",
    "spec_for",
    "strip_python",
    "supported_languages",
]

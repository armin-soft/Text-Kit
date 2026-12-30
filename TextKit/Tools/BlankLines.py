"""جمع‌کردن خطوط خالی تکراری، با احترام به بلوک‌های کد.

نسخه ۱۲ برای هر خط، کل فایل را از ابتدا اسکن می‌کرد (O(n²)) و تشخیص بلوک کد
شکننده بود. این نسخه یک اسکن خطی (O(n)) با ماشین حالت است و بلوک‌های کد
Markdown / reStructuredText / AsciiDoc / LaTeX / HTML را کاملاً دست‌نخورده نگه می‌دارد.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from enum import StrEnum
from pathlib import Path

from ..Core.Config import Config
from ..Core.Tool import Tool, TransformResult

MD_SUFFIXES = frozenset({".md", ".markdown", ".mdx", ".mdown", ".mkd", ".mkdn", ".mdwn", ".mdtxt", ".mdtext", ".qmd", ".rmd"})
RST_SUFFIXES = frozenset({".rst", ".rest"})
ADOC_SUFFIXES = frozenset({".adoc", ".asciidoc", ".asc"})
TEX_SUFFIXES = frozenset({".tex", ".latex", ".ltx", ".sty", ".cls"})
HTML_SUFFIXES = frozenset({".html", ".htm", ".xhtml", ".vue", ".svelte", ".astro", ".erb", ".hbs", ".handlebars", ".ejs", ".jinja", ".jinja2", ".twig"})

SENSITIVE_SUFFIXES = frozenset(
    {
        ".diff", ".patch", ".rej", ".orig", ".csv", ".tsv", ".psv", ".ssv", ".tab",
        ".srt", ".vtt", ".ass", ".ssa", ".sbv", ".ics", ".vcf", ".lock", ".sum",
        ".rtf", ".jsonl", ".ndjson", ".arff", ".bed", ".gff", ".gff3", ".gtf",
        ".sam", ".fastq", ".fq", ".fasta", ".fa", ".po", ".pot",
    }
)

_MD_FENCE_OPEN = re.compile(r"^(?P<fence>`{3,}|~{3,})(?P<info>.*)$")
_RST_DIRECTIVE = re.compile(
    r"^(?P<indent>\s*)\.\.\s+(?:code-block|sourcecode|code|literalinclude)::"
)
_ADOC_DELIM = re.compile(r"^(?P<dash>-{4,}|\.{4,})$")
_TEX_BEGIN = re.compile(r"\\begin\{(?P<env>verbatim\*?|lstlisting|minted)\}")
_TEX_END = re.compile(r"\\end\{(?P<env>verbatim\*?|lstlisting|minted)\}")
_HTML_PRE_OPEN = re.compile(r"<(?:pre|code|textarea)\b[^>]*>", re.IGNORECASE)
_HTML_PRE_CLOSE = re.compile(r"</(?:pre|code|textarea)\s*>", re.IGNORECASE)

class BlankLineMode(StrEnum):
    COLLAPSE = "collapse"
    REMOVE_ALL = "remove-all"

def iter_lines(text: str) -> Iterator[str]:
    """خط‌ها را با پایان‌خط اصلی‌شان تقسیم می‌کند."""
    for match in re.finditer(r"[^\r\n]*(?:\r\n|\r|\n|$)", text):
        chunk = match.group(0)
        if chunk:
            yield chunk

def split_ending(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith(("\n", "\r")):
        return line[:-1], line[-1]
    return line, ""

class _FenceTracker:
    """ماشین حالت تشخیص بلوک کد (هر خط یک بار، O(1))."""

    __slots__ = ("_char", "_delim", "_env", "_heredoc", "_html_depth", "_indent", "_kind", "_length", "_suffix", "_yaml_indent")

    def __init__(self, suffix: str) -> None:
        self._suffix = suffix.lower()
        self._kind: str | None = None
        self._char = ""
        self._length = 0
        self._indent = 0
        self._env = ""
        self._html_depth = 0
        self._delim = ""
        self._heredoc = ""
        self._yaml_indent = -1

    @property
    def inside(self) -> bool:
        return self._kind is not None

    def feed(self, line: str) -> bool:
        """آیا این خط داخل بلوک کد است؟ (قبل از به‌روزرسانی وضعیت)"""
        stripped = line.strip()
        was_inside = self.inside

        if self._kind == "md":
            if (
                stripped.startswith(self._char * self._length)
                and stripped.strip(self._char).strip() == ""
            ):
                self._kind = None
                return True
            return True

        if self._kind == "rst":
            if stripped and (len(line) - len(line.lstrip())) <= self._indent:
                self._kind = None
                return False
            return True

        if self._kind == "adoc":
            if stripped == self._delim:
                self._kind = None
            return True

        if self._kind == "tex":
            end = _TEX_END.search(line)
            if end and end.group("env").rstrip("*") == self._env.rstrip("*"):
                self._kind = None
            return True

        if self._kind == "html":
            self._html_depth += len(_HTML_PRE_OPEN.findall(line))
            self._html_depth -= len(_HTML_PRE_CLOSE.findall(line))
            if self._html_depth <= 0:
                self._kind = None
                self._html_depth = 0
            return True

        if self._suffix in MD_SUFFIXES and (found := _MD_FENCE_OPEN.match(stripped)):
            fence = found.group("fence")
            if not (fence[0] == "`" and "`" in found.group("info")):
                self._kind, self._char, self._length = "md", fence[0], len(fence)
                return True
        if self._suffix in RST_SUFFIXES and (found := _RST_DIRECTIVE.match(line)):
            self._kind, self._indent = "rst", len(found.group("indent"))
            return True
        if self._suffix in ADOC_SUFFIXES and _ADOC_DELIM.match(stripped):
            self._kind = "adoc"
            self._delim = stripped
            return True
        if self._suffix in TEX_SUFFIXES and (found := _TEX_BEGIN.search(line)):
            end = _TEX_END.search(line, found.end())
            if not (end and end.group("env").rstrip("*") == found.group("env").rstrip("*")):
                self._kind, self._env = "tex", found.group("env")
            return True
        if self._suffix in HTML_SUFFIXES and _HTML_PRE_OPEN.search(line):
            depth = len(_HTML_PRE_OPEN.findall(line)) - len(_HTML_PRE_CLOSE.findall(line))
            if depth > 0:
                self._kind = "html"
                self._html_depth = depth
            return True

        if self._kind == "string":
            if self._delim in line:
                self._kind = None
            return True
        if self._kind == "heredoc":
            if stripped.rstrip(";") == self._heredoc:
                self._kind = None
            return True
        if self._kind == "yaml":
            if not stripped or (len(line) - len(line.lstrip())) > self._yaml_indent:
                return True
            self._kind = None
            return False
        for delim in ('"""', chr(39) * 3, "`"):
            if line.count(delim) % 2 == 1 and self._suffix not in MD_SUFFIXES:
                self._kind, self._delim = "string", delim
                return True
        heredoc = re.search(r"<<[-~]?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", line)
        if heredoc and self._suffix in {".sh", ".bash", ".zsh", ".rb", ".php", ".pl", ".pm"}:
            self._kind, self._heredoc = "heredoc", heredoc.group(2)
            return True
        if self._suffix in {".yaml", ".yml"} and re.search(r":\s*[|>][+-]?\s*$", line):
            self._kind = "yaml"
            self._yaml_indent = len(line) - len(line.lstrip())
            return True
        return was_inside

class BlankLineTool(Tool):
    name = "blank-lines"
    title = "حذف خطوط خالی اضافی"
    description = "خطوط خالی پشت‌سرهم را جمع می‌کند و بلوک‌های کد را حفظ می‌کند"

    def __init__(
        self,
        config: Config | None = None,
        *,
        mode: BlankLineMode = BlankLineMode.COLLAPSE,
        max_blank: int = 1,
        trim_blank_whitespace: bool = True,
    ) -> None:
        super().__init__(config)
        self.mode = BlankLineMode(mode)
        self.max_blank = max(0, max_blank)
        self.trim_blank_whitespace = trim_blank_whitespace

    def accepts(self, path: Path) -> bool:
        if path.suffix.lower() in SENSITIVE_SUFFIXES:
            return False
        return super().accepts(path)

    def transform(self, text: str, path: Path | None = None) -> TransformResult:
        if path is not None and path.suffix.lower() in SENSITIVE_SUFFIXES:
            return TransformResult(text, 0, "فرمت حساس به خط خالی — دست‌نخورده")
        if not text:
            return TransformResult(text, 0)

        suffix = path.suffix.lower() if path else ""
        tracker = _FenceTracker(suffix)
        output: list[str] = []
        removed = 0
        trimmed = 0
        blank_run = 0

        for raw in iter_lines(text):
            body, ending = split_ending(raw)
            is_blank = body.strip() == ""
            protected = tracker.feed(body) if is_blank else False
            if not is_blank:
                tracker.feed(body)

            if is_blank and protected:
                output.append(raw)
                blank_run = 0
                continue

            if not is_blank:
                blank_run = 0
                output.append(raw)
                continue

            blank_run += 1
            limit = 0 if self.mode is BlankLineMode.REMOVE_ALL else self.max_blank
            if blank_run <= limit:
                if self.trim_blank_whitespace and body:
                    trimmed += 1
                    output.append(ending)
                else:
                    output.append(raw)
            else:
                removed += 1

        total = removed + trimmed
        if total == 0:
            return TransformResult(text, 0)
        parts = []
        if removed:
            parts.append(f"{removed} خط خالی اضافی حذف شد")
        if trimmed:
            parts.append(f"{trimmed} خط خالی از فاصله پاک شد")
        note = " · ".join(parts)
        return TransformResult("".join(output), total, note)

__all__ = ["SENSITIVE_SUFFIXES", "BlankLineMode", "BlankLineTool", "iter_lines", "split_ending"]

"""حذف کامنت از کد، با احترام کامل به رشته‌ها.

* یک اسکنر کاراکتری مشترک + مشخصات هر خانواده زبان (جدول، نه تابع جدا).
* پایتون با `tokenize` + `ast`: فقط بازه‌های کامنت/docstring حذف می‌شوند و
  بقیه دست‌نخورده می‌ماند. docstring تنها دستور یک بلوک با `pass` جایگزین
  می‌شود تا نحو نشکند.
* رشته‌ها شبیه‌سازی می‌شوند: نقل‌قول تکی/دوتایی/بک‌تیک، triple-quote،
  template literal، regex literal جاوااسکریپت، رشته‌های خام Rust/C++/C#/Go،
  heredoc پوسته/Ruby/Perl/PHP، رشته‌های Lua و PowerShell here-string.
* حالت پیش‌فرض `ALL` است: کامنت‌های انتهای خط (inline) هم حذف می‌شوند؛
  حالت `FULL_LINE` فقط با انتخاب صریح کاربر فعال می‌شود.
* دایرکتیوهای عملکردی ابزارها (noqa، type: ignore، eslint-disable،
  @ts-ignore، shellcheck، go:build، SPDX، modeline، کامنت‌های جادویی
  باندلرها مثل turbopackIgnore/webpackIgnore/@vite-ignore و مشابه)
  حذف نمی‌شوند،
  چون حذفشان رفتار لینتر/کامپایلر را تغییر می‌دهد.
* پوسته: `#` تنها وقتی کامنت است که آغازگر واژه باشد؛ `${#var}`، `$#` و
  بدنهٔ heredoc هرگز کامنت حساب نمی‌شوند.
* فرمت‌های بدون کامنت (JSON، CSV، متن ساده…) در فهرست صریح
  ``NO_COMMENT_EXTENSIONS`` هستند و ابزار کامنت آن‌ها را دست نمی‌زند؛
  ابزارهای دیگر (نیم‌فاصله/ایموجی/خط خالی) روی آن‌ها کار می‌کنند.
* فایل بدون پسوند با shebang از روی مفسرش شناخته می‌شود.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from dataclasses import dataclass, field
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
    line_start_tokens: tuple[str, ...] = ()
    block_tokens: tuple[tuple[str, str], ...] = ()
    strings: tuple[str, ...] = ('"', "'")
    triple_strings: bool = False
    hash_is_comment: bool = False
    nested_blocks: bool = False
    keep_shebang: bool = False
    apostrophe_literal: bool = False
    comment_needs_boundary: bool = False
    boundary_chars: str = " \t"
    char_literals: bool = False
    single_quote_strings: bool = False
    features: frozenset[str] = field(default_factory=frozenset)

def _spec(name: str, **kwargs: object) -> LangSpec:
    return LangSpec(name, **kwargs)  # type: ignore[arg-type]

PYTHON = _spec("Python", hash_is_comment=True, triple_strings=True, keep_shebang=True)
C_STYLE = _spec(
    "C/C++/JS", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"', "'"), char_literals=True, single_quote_strings=True,
)
JS = _spec(
    "JavaScript/TypeScript", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"', "'", "`"), features=frozenset({"js_regex"}),
)
NESTED_C = _spec(
    "Rust/Swift/Kotlin", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"',), char_literals=True, nested_blocks=True, triple_strings=True,
    features=frozenset({"rust_raw", "swift_raw"}),
)
RUST = _spec(
    "Rust", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"',), char_literals=True, nested_blocks=True,
    features=frozenset({"rust_raw"}),
)
SWIFT = _spec(
    "Swift", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"',), nested_blocks=True, triple_strings=True,
    features=frozenset({"swift_raw", "swift_interp"}),
)
KOTLIN = _spec(
    "Kotlin/Scala", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"',), char_literals=True, nested_blocks=True, triple_strings=True,
    features=frozenset({"dollar_interp"}),
)
DART = _spec(
    "Dart", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"', "'"), nested_blocks=True, triple_strings=True,
    single_quote_strings=True, features=frozenset({"dart_raw", "dollar_interp", "dollar_interp_single"}),
)
V_LANG = _spec(
    "V", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"', "'"), nested_blocks=True, single_quote_strings=True,
    features=frozenset({"dart_raw", "dollar_interp", "dollar_interp_single"}),
)
ZIG = _spec(
    "Zig", line_tokens=("//",), strings=('"',), char_literals=True,
    features=frozenset({"zig_multiline"}),
)
GROOVY = _spec(
    "Groovy", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"', "'"), triple_strings=True, single_quote_strings=True,
    features=frozenset({"dollar_interp"}),
)
GO = _spec(
    "Go", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"', "`"),
    char_literals=True, features=frozenset({"raw_backtick"}),
)
CPP = _spec(
    "C++", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"',),
    char_literals=True, features=frozenset({"cpp_raw"}),
)
CSHARP = _spec(
    "C#", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"',),
    char_literals=True, features=frozenset({"csharp_strings"}),
)
JAVA = _spec(
    "Java", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"',),
    char_literals=True, triple_strings=True,
)
D_LANG = _spec(
    "D", line_tokens=("//",), block_tokens=(("/+", "+/"), ("/*", "*/")),
    strings=('"', "`"), char_literals=True, features=frozenset({"raw_backtick", "d_raw"}),
)
PHP = _spec(
    "PHP", line_tokens=("//",), block_tokens=(("/*", "*/"),), hash_is_comment=True,
    strings=('"', "'"), features=frozenset({"php_attributes", "heredocs"}),
)
HASH = _spec(
    "Hash(#)", hash_is_comment=True, strings=('"', "'"), apostrophe_literal=True,
    comment_needs_boundary=True,
)
HASH_CODE = _spec("Hash code(#)", hash_is_comment=True, strings=('"', "'"))
RUBY = _spec(
    "Ruby", hash_is_comment=True, strings=('"', "'"),
    features=frozenset({"pod_blocks", "heredocs", "ruby_percent"}),
)
PERL = _spec(
    "Perl", hash_is_comment=True, strings=('"', "'"),
    features=frozenset({"pod_blocks", "heredocs", "perl_q"}),
)
SHELL = _spec("Shell", hash_is_comment=True, strings=('"', "'"), keep_shebang=True)
POWERSHELL = _spec(
    "PowerShell", hash_is_comment=True, block_tokens=(("<#", "#>"),),
    strings=('"', "'"), features=frozenset({"powershell_here"}),
)
TOML_YAML = _spec(
    "TOML/YAML", hash_is_comment=True, strings=('"', "'"), triple_strings=True,
    comment_needs_boundary=True,
)
INI = _spec(
    "INI", line_tokens=(";",), hash_is_comment=True, strings=('"', "'"),
    apostrophe_literal=True, comment_needs_boundary=True,
)
PROPERTIES = _spec(
    "Properties", line_start_tokens=("#", "!"), strings=(), comment_needs_boundary=False,
)
HTML = _spec(
    "HTML", block_tokens=(("<!--", "-->"),), strings=('"', "'"),
    features=frozenset({"quotes_after_equals"}),
)
MIXED_WEB = _spec(
    "Vue/Svelte/Astro", line_tokens=("//",),
    block_tokens=(("<!--", "-->"), ("/*", "*/")), strings=('"', "'", "`"),
    comment_needs_boundary=True, boundary_chars=" \t;{}()",
    features=frozenset({"js_regex"}),
)
CSS = _spec("CSS", block_tokens=(("/*", "*/"),), strings=('"', "'"))
SCSS = _spec("SCSS/Less", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"', "'"))
JSONC = _spec(
    "JSONC/JSON5", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    strings=('"', "'"), comment_needs_boundary=True, boundary_chars=" \t;{}[,",
)
LUA = _spec(
    "Lua", line_tokens=("--",),
    block_tokens=(("--[==[", "]==]"), ("--[=[", "]=]"), ("--[[", "]]")),
    strings=('"', "'"), features=frozenset({"lua_long"}),
)
SQL = _spec(
    "SQL", line_tokens=("--",), block_tokens=(("/*", "*/"),),
    strings=('"', "'", "`"), features=frozenset({"doubled_quote"}),
)
MYSQL = _spec(
    "MySQL", line_tokens=("-- ", "#"), block_tokens=(("/*", "*/"),),
    strings=('"', "'", "`"), features=frozenset({"doubled_quote"}),
)
HASKELL = _spec(
    "Haskell", line_tokens=("--",), block_tokens=(("{-", "-}"),),
    strings=('"',), char_literals=True, nested_blocks=True,
)
ELM = _spec(
    "Elm", line_tokens=("--",), block_tokens=(("{-", "-}"),),
    strings=('"',), char_literals=True, nested_blocks=True, triple_strings=True,
)
PERCENT = _spec("Percent(%)", line_tokens=("%",), strings=('"', "'"))
MATLAB = _spec(
    "MATLAB", line_tokens=("%",), block_tokens=(("%{", "%}"),), strings=('"',),
)
TEX = _spec("LaTeX", line_tokens=("%",), strings=())
TEXINFO = _spec("Texinfo", line_start_tokens=("@c ", "@comment "), strings=())
SEMICOLON = _spec("Semicolon(;)", line_tokens=(";",), strings=('"',))
LISP = _spec(
    "Lisp", line_tokens=(";",), block_tokens=(("#|", "|#"),), strings=('"',),
    nested_blocks=True,
)
VB = _spec(
    "Visual Basic", line_tokens=("'",), line_start_tokens=("Rem ", "REM ", "rem "),
    strings=('"',), features=frozenset({"doubled_quote"}),
)
BATCH = _spec(
    "Batch", line_start_tokens=("::", "rem ", "REM ", "Rem ", "@rem ", "@REM "),
    strings=('"',),
)
COBOL = _spec("COBOL", line_tokens=("*>",), strings=('"', "'"))
FORTRAN = _spec(
    "Fortran", line_tokens=("!",), strings=('"', "'"),
    features=frozenset({"doubled_quote"}),
)
PASCAL = _spec(
    "Pascal", line_tokens=("//",), block_tokens=(("(*", "*)"), ("{", "}")),
    strings=("'",), features=frozenset({"doubled_quote"}),
)
OCAML = _spec(
    "OCaml/F#", block_tokens=(("(*", "*)"),), strings=('"',), nested_blocks=True,
)
FSHARP = _spec(
    "F#", line_tokens=("//",), block_tokens=(("(*", "*)"),), strings=('"',),
    nested_blocks=True, triple_strings=True,
)
ADA = _spec(
    "Ada", line_tokens=("--",), strings=('"',), features=frozenset({"doubled_quote"}),
)
APPLESCRIPT = _spec(
    "AppleScript", line_tokens=("--", "#"), block_tokens=(("(*", "*)"),),
    strings=('"',), nested_blocks=True,
)
AHK = _spec(
    "AutoHotkey", line_tokens=(";",), block_tokens=(("/*", "*/"),), strings=('"',),
    comment_needs_boundary=True,
)
AUTOIT = _spec(
    "AutoIt", line_tokens=(";",), block_tokens=(("#cs", "#ce"), ("#comments-start", "#comments-end")),
    strings=('"', "'"),
)
NIX = _spec(
    "Nix", hash_is_comment=True, block_tokens=(("/*", "*/"),), strings=('"',),
    features=frozenset({"nix_indented"}),
)
BAZEL = _spec("Bazel/Starlark", hash_is_comment=True, strings=('"', "'"), triple_strings=True)
JULIA = _spec(
    "Julia", hash_is_comment=True, block_tokens=(("#=", "=#"),), strings=('"',),
    triple_strings=True, nested_blocks=True,
)
NIM = _spec(
    "Nim", hash_is_comment=True, block_tokens=(("#[", "]#"),), strings=('"', "'"),
    triple_strings=True, nested_blocks=True,
)
CMAKE = _spec(
    "CMake", hash_is_comment=True, block_tokens=(("#[[", "]]"), ("#[=[", "]=]")),
    strings=('"',), comment_needs_boundary=True,
)
HCL = _spec(
    "HCL/Terraform", line_tokens=("//",), block_tokens=(("/*", "*/"),),
    hash_is_comment=True, strings=('"',), features=frozenset({"heredocs"}),
)
GOMOD = _spec("Go module", line_tokens=("//",), strings=())
ASM = _spec(
    "Assembly", line_tokens=(";", "#", "//"), block_tokens=(("/*", "*/"),),
    strings=('"', "'"), comment_needs_boundary=True,
)
TCL = _spec("Tcl", line_start_tokens=("#",), strings=('"',))
VIM = _spec("Vimscript", line_start_tokens=('"',), strings=("'",))
ORG = _spec("Org", line_start_tokens=("# ",), strings=())
RST = _spec(
    "reStructuredText", line_start_tokens=(".. ",), strings=(),
    features=frozenset({"rst_guard"}),
)
ADOC = _spec(
    "AsciiDoc", line_start_tokens=("//",), block_tokens=(("////", "////"),), strings=(),
)
COFFEE = _spec(
    "CoffeeScript", hash_is_comment=True, block_tokens=(("###", "###"),),
    strings=('"', "'"),
)
GRAPHQL = _spec("GraphQL", hash_is_comment=True, strings=('"',), triple_strings=True)
ELIXIR = _spec("Elixir", hash_is_comment=True, strings=('"',), triple_strings=True)
ERB = _spec("ERB", block_tokens=(("<%#", "%>"), ("<!--", "-->")), strings=('"', "'"))
EJS = _spec("EJS", block_tokens=(("<%#", "%>"), ("<!--", "-->")), strings=('"', "'"))
HANDLEBARS = _spec(
    "Handlebars", block_tokens=(("{{!--", "--}}"), ("{{!", "}}"), ("<!--", "-->")),
    strings=('"', "'"),
)
JINJA = _spec("Jinja/Twig", block_tokens=(("{#", "#}"), ("<!--", "-->")), strings=('"', "'"))
LIQUID = _spec(
    "Liquid", block_tokens=(("{% comment %}", "{% endcomment %}"), ("<!--", "-->")),
    strings=('"', "'"),
)
BLADE = _spec(
    "Blade", block_tokens=(("{{--", "--}}"), ("<!--", "-->"), ("/*", "*/")),
    line_tokens=("//",), strings=('"', "'"), comment_needs_boundary=True,
    boundary_chars=" \t;{}()",
)
RAZOR = _spec(
    "Razor", block_tokens=(("@*", "*@"), ("<!--", "-->"), ("/*", "*/")),
    line_tokens=("//",), strings=('"', "'"), comment_needs_boundary=True,
    boundary_chars=" \t;{}()",
)
ASPX = _spec(
    "ASP/JSP", block_tokens=(("<%--", "--%>"), ("<!--", "-->"), ("/*", "*/")),
    line_tokens=("//",), strings=('"', "'"), comment_needs_boundary=True,
    boundary_chars=" \t;{}()",
)
VELOCITY = _spec("Velocity", line_tokens=("##",), block_tokens=(("#*", "*#"),), strings=('"', "'"))
SMARTY = _spec("Smarty", block_tokens=(("{*", "*}"), ("<!--", "-->")), strings=('"', "'"))
MUSTACHE = _spec(
    "Mustache", block_tokens=(("{{!", "}}"), ("<!--", "-->")), strings=('"', "'"),
)
HAML = _spec("Haml", line_start_tokens=("-#",), block_tokens=(("<!--", "-->"),), strings=('"', "'"))
SLIM = _spec("Slim", line_start_tokens=("/",), strings=('"', "'"))
PUG = _spec("Pug", line_start_tokens=("//-", "//"), strings=('"', "'"))
PLANTUML = _spec(
    "PlantUML", line_start_tokens=("'",), block_tokens=(("/'", "'/"),), strings=('"',),
)
MERMAID = _spec("Mermaid", line_tokens=("%%",), strings=('"',))
MATHEMATICA = _spec("Mathematica", block_tokens=(("(*", "*)"),), strings=('"',), nested_blocks=True)
Q_LANG = _spec("q/kdb+", line_start_tokens=("/",), strings=('"',))
FORTH = _spec("Forth", line_start_tokens=("\\ ",), block_tokens=(("(", ")"),), strings=('"',))

_LANG_BY_SUFFIX: dict[str, LangSpec] = {}

def _map(spec: LangSpec, suffixes: str) -> None:
    for item in suffixes.split():
        key = item if item.startswith(".") else f".{item}"
        if key in _LANG_BY_SUFFIX:
            raise ValueError(f"پسوند تکراری در نگاشت کامنت: {key}")
        _LANG_BY_SUFFIX[key] = spec

_map(PYTHON, "py pyw pyi pyx pxd ipy rpy tac wsgi spec sage")
_map(JS, "js mjs cjs jsx ts mts cts tsx ls qml qmltypes")
_map(C_STYLE, "aidl c h cc hpp hxx hh proto thrift capnp fbs msg srv action idl "
               "webidl wit smithy sol move cairo noir fe vy vyper tact func yul huff gs gjs "
               "vala vapi metal cl ispc cu cuh glsl vert frag geom comp tesc tese mesh task "
               "rgen rint rahit rchit rmiss rcall hlsl cg cginc shader compute wgsl gdshader "
               "sv svh vh pbxproj xcconfig modulemap")
_map(JAVA, "java gradle")
_map(GROOVY, "groovy gvy gy gsh")
_map(RUST, "rs")
_map(SWIFT, "swift")
_map(KOTLIN, "kt kts ktm scala sc")
_map(DART, "dart")
_map(ZIG, "zig zir")
_map(V_LANG, "v vv vsh")
_map(NESTED_C, "res rei purs")
_map(CPP, "cpp cxx mm")
_map(CSHARP, "cs csx cake")
_map(GO, "go")
_map(D_LANG, "d di")
_map(PHP, "php php3 php4 php5 php7 php8 phps phtml ctp")
_map(RUBY, "rb rake gemspec ru rabl jbuilder mspec podspec thor irbrc")
_map(PERL, "pl pm t")
_map(HASH_CODE, "r cr ecr raku rakumod rakutest nqp pod6 roc bqn uiua")
_map(C_STYLE, "gleam strings")
_map(ELIXIR, "ex exs")
_map(JULIA, "jl")
_map(NIM, "nim nims nimble")
_map(PERCENT, "erl hrl es escript xrl yrl lfe abc")
_map(TEX, "tex latex ltx sty cls bib bst dtx ins ly ily")
_map(TEXINFO, "texi texinfo info")
_map(HTML, "ent qrc ovf html htm xhtml shtml xml xsd xsl xslt svg rss atom plist opml kml gpx osm wxml "
           "axml xaml storyboard xib entitlements resx nuspec wxs wxi csproj vbproj fsproj "
           "vcxproj filters props targets config sitemap wsdl wadl "
           "rng sch dtd xmp mxml fxml ui glade md markdown mdx mdown mkd mkdn mdwn mdtxt mdtext "
           "qmd rmd textile wiki creole mediawiki graphml bpmn dmn xmi uml sysml musicxml mei "
           "mscx vot ttml dfxp user")
_map(MIXED_WEB, "vue svelte astro")
_map(CSS, "css")
_map(SCSS, "scss sass less styl postcss pcss")
_map(JSONC, "jsonc json5 code-workspace sublime-project sublime-settings")
_map(LUA, "lua p8")
_map(SQL, "sql psql pgsql plsql pls pks pkb ddl dml hql cql")
_map(MYSQL, "mysql")
_map(HASKELL, "hs lhs hsc dhall idr idr2 lidr agda lagda")
_map(ELM, "elm")
_map(LISP, "clj cljs cljc cljx edn boot scm ss rkt rktl rktd lisp lsp el fnl hy janet carp")
_map(SEMICOLON, "reg inf iss godot tscn tres import")
_map(VB, "vb vbs bas frm ctl dsr pag vba")
_map(BATCH, "bat cmd btm")
_map(COBOL, "cob cbl cobol cpy")
_map(FORTRAN, "f f77 f90 f95 f03 f08 f18 for ftn")
_map(PASCAL, "pas pp dpr dpk lpr inc")
_map(OCAML, "ml mli mly mll")
_map(FSHARP, "fs fsx fsi fsscript")
_map(ADA, "adb ads ada gpr")
_map(_spec("VHDL", line_tokens=("--",), strings=('"',), features=frozenset({"doubled_quote"})),
     "vhd vhdl")
_map(APPLESCRIPT, "applescript")
_map(AHK, "ahk ahk2")
_map(AUTOIT, "au3")
_map(NIX, "nix")
_map(BAZEL, "bzl bazel star sky")
_map(CMAKE, "cmake")
_map(HCL, "hcl tf tfvars nomad")
_map(ASM, "asm s nasm gas")
_map(SHELL, "sh bash zsh fish ksh csh tcsh ash dash mksh pdksh rc shell command tool bats "
            "zunit envrc")
_map(POWERSHELL, "ps1 psm1 psd1 ps1xml psc1 pssc cdxml")
_map(TOML_YAML, "toml yaml yml workflow")
_map(INI, "ini cfg conf desktop directory service timer socket mount automount "
          "path slice scope target device nspawn link netdev network nmconnection")
_map(PROPERTIES, "properties")
_map(HASH, "env editorconfig gitignore gitattributes gitmodules dockerignore npmrc babelrc "
           "eslintrc prettierrc mk mak meson ninja gn gni am ac m4 in ucf qsf xdc sdc rules "
           "hwdb preseed ks cue jsonnet libsonnet rego opa feature story robot resource fea "
           "mtl off gap pri pro sln just")
_map(GRAPHQL, "gql graphql gqls")
_map(COFFEE, "coffee litcoffee iced cjsx")
_map(ERB, "erb rhtml")
_map(EJS, "ejs eta")
_map(HANDLEBARS, "hbs handlebars")
_map(MUSTACHE, "mustache")
_map(JINJA, "njk nunjucks jinja jinja2 j2 twig volt latte dust soy hamlc slm skim emblem "
            "dtml pt cpt zpt mako heex eex leex marko riot")
_map(LIQUID, "liquid")
_map(RAZOR, "razor cshtml vbhtml")
_map(ASPX, "asp aspx ascx asmx ashx master jsp jspf tag gsp")
_map(VELOCITY, "vm vtl")
_map(_spec("FreeMarker", block_tokens=(("<#--", "-->"), ("<!--", "-->")), strings=('"', "'")),
     "ftl ftlh")
_map(SMARTY, "tpl swig")
_map(HAML, "haml")
_map(SLIM, "slim")
_map(PUG, "pug jade")
_map(RST, "rst rest rtxt")
_map(ADOC, "adoc asciidoc ad")
_map(ORG, "org")
_map(_spec("Typst", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"',),
           nested_blocks=True), "typ typst")
_map(_spec("GDScript", hash_is_comment=True, strings=('"', "'"), triple_strings=True),
     "gd gdscript")
_map(_spec("NSIS", line_tokens=(";", "#"), block_tokens=(("/*", "*/"),), strings=('"', "'")),
     "nsi nsh")
_map(_spec("Cypher", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"', "'")),
     "cypher cyp")
_map(_spec("SPARQL", hash_is_comment=True, strings=('"', "'"), triple_strings=True),
     "sparql rq")
_map(_spec("Prisma", line_tokens=("//",), strings=('"',)), "prisma")
_map(_spec("DBML", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"', "'")),
     "dbml")
_map(_spec("DAX/PowerQuery", line_tokens=("//", "--"), block_tokens=(("/*", "*/"),),
           strings=('"',)), "dax pq mquery")
_map(_spec("Lean", line_tokens=("--",), block_tokens=(("/-", "-/"),), strings=('"',),
           nested_blocks=True), "lean koka dafny dfy")
_map(_spec("Coq", block_tokens=(("(*", "*)"),), strings=('"',), nested_blocks=True), "coq thy")
_map(_spec("SML", block_tokens=(("(*", "*)"),), strings=('"',), nested_blocks=True),
     "sml sig fun")
_map(_spec("Lexer/Parser", line_tokens=("//",), block_tokens=(("/*", "*/"),),
           strings=('"', "'")), "lex yacc l y rl ragel g g4 pegjs peg ohm pest lalrpop ebnf "
           "bnf abnf")
_map(_spec("Odin/Vale", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"', "`"),
           char_literals=True, nested_blocks=True), "odin jakt carbon vale bend moon teal tl "
           "hx hxsl")
_map(_spec("Tcl", line_start_tokens=("#",), strings=('"',)), "tcl tk exp")
_map(_spec("Awk/Sed", hash_is_comment=True, strings=('"',)), "awk gawk mawk nawk sed")
_map(MATHEMATICA, "nb wl wls")
_map(_spec("Magma/Singular", line_tokens=("//",), block_tokens=(("/*", "*/"),),
           strings=('"',)), "mag singular")
_map(_spec("SPSS/SAS/Stata", line_tokens=("//",), block_tokens=(("/*", "*/"),),
           line_start_tokens=("* ",), strings=('"', "'")), "sps sas do ado")
_map(_spec("Graphviz", line_tokens=("//", "#"), block_tokens=(("/*", "*/"),),
           strings=('"',)), "dot gv")
_map(PLANTUML, "puml plantuml")
_map(MERMAID, "mmd mermaid")
_map(_spec("D2", hash_is_comment=True, strings=('"', "'")), "d2")
_map(_spec("BDF", line_start_tokens=("COMMENT ",), strings=()), "bdf")
_map(_spec("Glyphs", line_tokens=("//",), block_tokens=(("/*", "*/"),), strings=('"',)),
     "glyphs")
_map(_spec("Kern", line_start_tokens=("!",), strings=()), "kern krn")
_map(_spec("Reaper", line_tokens=(";",), strings=('"',)), "rpp")
_map(_spec("Simulink", line_tokens=("%",), strings=('"', "'")), "mdl")
_map(_spec("GROMACS", line_tokens=(";",), strings=()), "top itp mdp")
_map(_spec("CIF", hash_is_comment=True, strings=('"', "'")), "cif")
_map(Q_LANG, "q")

NO_COMMENT_EXTENSIONS: frozenset[str] = frozenset(
    [".txt", ".text", ".log", ".err", ".trace", ".nfo", ".diz", ".ans", ".asc", ".me", ".1st", ".1", ".2", ".3", ".4", ".5", ".6", ".7", ".8", ".9", ".man", ".troff", ".groff", ".rtf", ".ipynb", ".pod", ".rdoc", ".lrc", ".json", ".jsonl", ".ndjson", ".geojson", ".topojson", ".har", ".webmanifest", ".jsonld", ".mcmeta", ".xcstrings", ".avsc", ".csv", ".tsv", ".psv", ".ssv", ".dif", ".tab", ".arff", ".ics", ".vcf", ".srt", ".vtt", ".ass", ".ssa", ".sbv", ".m3u", ".m3u8", ".lock", ".sum", ".pem", ".crt", ".cer", ".key", ".pub", ".sha256", ".sha512", ".sha1", ".md5", ".po", ".pot", ".diff", ".patch", ".rej", ".orig", ".hex", ".ihex", ".srec", ".mot", ".s19", ".s28", ".s37", ".lst", ".map", ".sym", ".dxf", ".gltf", ".wkt", ".gml", ".sfd", ".fasta", ".fa", ".fastq", ".fq", ".sam", ".bed", ".gff", ".gff3", ".gtf", ".bedgraph", ".wig", ".narrowpeak", ".broadpeak", ".mol", ".sdf", ".xyz", ".mol2", ".pqr", ".gro"]
)

_LANG_BY_NAME: dict[str, LangSpec] = {
    "makefile": HASH, "gnumakefile": HASH, "bsdmakefile": HASH,
    "dockerfile": HASH, "containerfile": HASH, "cmakelists.txt": CMAKE,
    "meson.build": HASH, "meson_options.txt": HASH,
    "rakefile": RUBY, "gemfile": RUBY, "guardfile": RUBY, "capfile": RUBY,
    "podfile": RUBY, "fastfile": RUBY, "appfile": RUBY, "matchfile": RUBY,
    "pluginfile": RUBY, "brewfile": RUBY, "vagrantfile": RUBY, "berksfile": RUBY,
    "cheffile": RUBY, "thorfile": RUBY, "puppetfile": RUBY, "deliverfile": RUBY,
    "snapfile": RUBY, "gymfile": RUBY, "scanfile": RUBY,
    "jenkinsfile": JAVA, "justfile": HASH, ".justfile": HASH,
    "taskfile": TOML_YAML, "procfile": HASH,
    "build": BAZEL, "build.bazel": BAZEL, "workspace": BAZEL,
    "workspace.bazel": BAZEL, "module.bazel": BAZEL,
    "pipfile": TOML_YAML, "go.mod": GOMOD, "go.work": GOMOD,
    "sconstruct": PYTHON, "sconscript": PYTHON, "wscript": PYTHON,
    "manifest.in": HASH,
    ".gitignore": HASH, ".gitattributes": HASH, ".gitmodules": HASH,
    ".dockerignore": HASH, ".helmignore": HASH, ".npmignore": HASH,
    ".eslintignore": HASH, ".prettierignore": HASH, ".stylelintignore": HASH,
    ".babelignore": HASH, ".hgignore": HASH, ".tfignore": HASH,
    ".gcloudignore": HASH, ".containerignore": HASH, ".editorconfig": INI,
    ".npmrc": INI, ".yarnrc": TOML_YAML, ".babelrc": JSONC, ".eslintrc": JSONC,
    ".prettierrc": JSONC, ".stylelintrc": JSONC, ".browserslistrc": HASH,
    ".bashrc": SHELL, ".bash_profile": SHELL, ".bash_aliases": SHELL,
    ".zshrc": SHELL, ".zshenv": SHELL, ".zprofile": SHELL, ".profile": SHELL,
    ".vimrc": VIM, ".gvimrc": VIM, ".tmux.conf": HASH,
    ".clang-format": TOML_YAML, ".clang-tidy": TOML_YAML,
    ".coveragerc": INI, ".pylintrc": INI, ".flake8": INI, ".isort.cfg": INI,
    ".env": HASH, ".env.example": HASH, ".env.sample": HASH, ".env.template": HASH,
    ".mailmap": HASH, ".git-blame-ignore-revs": HASH, ".envrc": SHELL,
    ".inputrc": HASH, ".screenrc": HASH, ".curlrc": HASH, ".wgetrc": HASH,
    ".gemrc": TOML_YAML, ".irbrc": RUBY, ".pryrc": RUBY, ".my.cnf": INI,
    ".condarc": TOML_YAML, ".bowerrc": JSONC, ".flowconfig": INI,
    ".buckconfig": INI, ".bazelrc": HASH, ".swiftformat": HASH,
    ".psqlrc": SQL, ".sqliterc": SQL,
}

_SHEBANG_SPECS: dict[str, LangSpec] = {
    "python": PYTHON, "python3": PYTHON, "pypy": PYTHON,
    "node": JS, "nodejs": JS, "deno": JS, "bun": JS,
    "ruby": RUBY, "perl": PERL, "php": PHP,
    "sh": SHELL, "bash": SHELL, "zsh": SHELL, "fish": SHELL, "ksh": SHELL,
    "dash": SHELL, "ash": SHELL, "pwsh": POWERSHELL, "powershell": POWERSHELL,
    "lua": LUA, "rscript": HASH_CODE, "julia": JULIA, "groovy": GROOVY,
    "scala": KOTLIN, "kotlin": KOTLIN, "swift": SWIFT,
    "tclsh": TCL, "wish": TCL, "awk": HASH, "gawk": HASH, "sed": HASH,
    "make": HASH, "just": HASH, "nu": HASH, "elvish": HASH, "xonsh": PYTHON,
}

def _spec_from_shebang(text: str) -> LangSpec | None:
    first = text.splitlines()[0] if text else ""
    if not first.startswith("#!"):
        return None
    parts = first[2:].strip().split()
    if not parts:
        return None
    program = Path(parts[0]).name.lower()
    if program == "env":
        rest = [p for p in parts[1:] if not p.startswith("-")]
        if not rest:
            return None
        program = Path(rest[0]).name.lower()
    program = re.sub(r"[\d.]+$", "", program)
    return _SHEBANG_SPECS.get(program)

def _spec_from_content(suffix: str, text: str) -> LangSpec | None:
    """پسوندهای مبهم با نگاه به محتوا تعیین می‌شوند."""
    head = text[:4096]
    if suffix == ".m":
        if re.search(r"(?m)^\s*%|^\s*function\b|^\s*classdef\b", head) and "#import" not in head:
            return MATLAB
        return C_STYLE
    if suffix == ".pl":
        if re.search(r"(?m)^\s*:-|^\s*\?-", head):
            return PERCENT
        return PERL
    if suffix == ".v":
        if re.search(r"\b(Theorem|Lemma|Proof|Qed|Definition)\b", head):
            return _LANG_BY_SUFFIX.get(".coq")
        return V_LANG
    if suffix == ".pro":
        if re.search(r"(?m)^\s*:-", head):
            return PERCENT
        return HASH
    if suffix == ".inc":
        if "<?php" in head:
            return PHP
        return C_STYLE
    if suffix == ".pp":
        if re.search(r"(?m)^\s*(class|define|node)\s+\w+", head):
            return HASH
        return PASCAL
    return None

def spec_for(path: Path, text: str | None = None) -> LangSpec | None:
    name = path.name.lower()
    if name in _LANG_BY_NAME:
        return _LANG_BY_NAME[name]
    if name.startswith((".env.", "dockerfile.", "containerfile.", "makefile.", "procfile.")):
        return HASH
    if name.endswith((".dockerfile", ".containerfile")):
        return HASH
    if name.endswith(".blade.php"):
        return BLADE
    suffix = path.suffix.lower()
    if text is not None and suffix in {".m", ".pl", ".v", ".pro", ".inc", ".pp"}:
        found = _spec_from_content(suffix, text)
        if found is not None:
            return found
    if suffix == ".m":
        return C_STYLE
    if suffix in _LANG_BY_SUFFIX:
        return _LANG_BY_SUFFIX[suffix]
    if text is not None:
        return _spec_from_shebang(text)
    if not suffix or suffix not in NO_COMMENT_EXTENSIONS:
        try:
            if path.is_file():
                with path.open("rb") as handle:
                    head = handle.read(256).decode("utf-8", errors="ignore")
                return _spec_from_shebang(head)
        except OSError:
            return None
    return None

def _line_end(text: str, start: int) -> int:
    ends = [pos for pos in (text.find("\n", start), text.find("\r", start)) if pos != -1]
    return min(ends) if ends else len(text)

def _find_comment_spans_shell(text: str) -> list[Span]:
    """اسکنر مخصوص پوسته.

    در پوسته، `#` تنها وقتی کامنت است که آغازگر یک واژه باشد: ابتدای خط یا
    بعد از فاصله/تب یا عملگر (`;`، `&`، `|`، `(`، `)`، `<`، `>`). بنابراین
    `$#`، `${#var}`، `${var#pat}`، `foo#bar`، `x=1#v` و `#` داخل regex در
    `[[ … =~ ^(#|$) ]]` کامنت نیستند: پرانتزِ وسط واژه (regex/extglob) آغاز
    واژه نمی‌سازد و داخل `[[ ]]` و `(( ))` هم `#` چسبیده به واژه لفظی است.
    نقل‌قولهای تکی/دوتایی، بک‌تیک و `$(( ))` به‌صورت لفظی پیمایش می‌شوند و
    بدنهٔ heredoc (تا خط terminator) کلاً دست‌نخورده است.
    """
    spans: list[Span] = []
    stack: list[str] = []
    pending_heredocs: list[str] = []
    active_heredoc: str | None = None
    word_start = True
    cond_depth = 0
    prev_char = ""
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
            word_start = True
            prev_char = ""
            continue

        if top == "'":
            if ch == "'":
                stack.pop()
                word_start = False
                prev_char = ch
            i += 1
            continue

        if top == '"':
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                stack.pop()
                word_start = False
                prev_char = ch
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
            if ch == "\n":
                word_start = True
            i += 1
            continue

        if top == "`":
            if ch == "\\":
                i += 2
                continue
            if ch == "`":
                stack.pop()
                word_start = False
                prev_char = ch
            i += 1
            continue

        if ch == "\\":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt not in ("", "\n"):
                word_start = False
                prev_char = nxt
            i += 2
            continue
        if ch == "\n":
            word_start = True
            prev_char = ""
            i += 1
            if pending_heredocs and active_heredoc is None:
                active_heredoc = pending_heredocs.pop(0)
            continue

        if ch == "#" and top != "${" and word_start:
            end = _line_end(text, i)
            spans.append((i, end))
            i = end
            word_start = True
            prev_char = ""
            continue

        if ch in " \t\r":
            word_start = True
            prev_char = ch
            i += 1
            continue

        if ch == "'":
            stack.append("'")
            word_start = False
            i += 1
            continue
        if ch == '"':
            stack.append('"')
            word_start = False
            i += 1
            continue
        if ch == "`":
            stack.append("`")
            word_start = False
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
            word_start = False
            prev_char = ")"
            continue

        if (
            cond_depth == 0
            and word_start
            and top in ("", "$(")
            and text.startswith("((", i)
        ):
            depth = 2
            j = i + 2
            while j < n and depth:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                j += 1
            i = j
            word_start = True
            prev_char = ")"
            continue

        if text.startswith(("${", "$("), i):
            stack.append(text[i : i + 2])
            word_start = False
            i += 2
            continue

        if (
            cond_depth == 0
            and word_start
            and top in ("", "$(")
            and text.startswith("[[", i)
            and i + 2 < n
            and text[i + 2] in " \t(!"
        ):
            cond_depth = 1
            word_start = False
            prev_char = "["
            i += 2
            continue

        if (
            cond_depth > 0
            and text.startswith("]]", i)
            and prev_char in (" ", "\t", ")", "")
        ):
            cond_depth = 0
            word_start = True
            prev_char = "]"
            i += 2
            continue

        if ch == "$":
            word_start = False
            prev_char = "$"
            i += 1
            continue

        if ch == "(":
            if cond_depth > 0:
                word_start = False
                stack.append("(w")
            elif word_start or prev_char in ("=", "<", ">", "|", "&", ";"):
                stack.append("(")
                word_start = True
            else:
                stack.append("(w")
                word_start = False
            prev_char = "("
            i += 1
            continue
        if ch == ")" and top in ("(", "(w", "$("):
            stack.pop()
            word_start = top == "(" and cond_depth == 0
            prev_char = ")"
            i += 1
            continue
        if ch == "}" and top == "${":
            stack.pop()
            word_start = False
            prev_char = "}"
            i += 1
            continue

        if ch == "<" and top in ("", "$(") and text.startswith("<<", i):
            if text.startswith("<<<", i):
                word_start = True
                prev_char = "<"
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
                    prev_char = text[j]
            else:
                k = j
                while k < n and (text[k].isalnum() or text[k] in "_.-"):
                    k += 1
                if k > j:
                    term = text[j:k]
                    i = k
                    prev_char = text[k - 1]
            if term:
                pending_heredocs.append(term)
                word_start = False
                continue
            word_start = True
            prev_char = "<"
            i += 2
            continue

        if ch in ";&|<>":
            word_start = cond_depth == 0
            prev_char = ch
            i += 1
            continue
        if ch == ")":
            word_start = cond_depth == 0
            prev_char = ch
            i += 1
            continue
        if ch == "}":
            word_start = cond_depth == 0
            prev_char = ch
            i += 1
            continue

        word_start = False
        prev_char = ch
        i += 1

    return spans

_HEREDOC_RE = re.compile(r"<<[-~]?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_RUST_RAW_RE = re.compile(r'(?:br|r)(#+)"')
_SWIFT_RAW_RE = re.compile(r'(#+)"')
_CPP_RAW_RE = re.compile(r'(?:u8|u|U|L)?R"([^()\s\\]{0,16})\(')
_PERL_Q_RE = re.compile(r"\b(qq|qw|qr|q|m|s|y|tr)(?=[^A-Za-z0-9_\s])")
_RUBY_PERCENT_RE = re.compile(r"%([qQwWiIrs])?([^A-Za-z0-9_\s])")
_POD_START_RE = re.compile(r"(?m)^=(?:begin|pod|head\d|over|item|for|encoding)\b")
_POD_END_RE = re.compile(r"(?m)^=(?:cut|end)\b")
_DATA_END_RE = re.compile(r"(?m)^__(?:END|DATA)__\s*$")

def _skip_heredoc_body(text: str, start: int, term: str) -> int:
    """از ابتدای خط بعد از opener تا پایان خط terminator (شامل آن)."""
    line_end = text.find("\n", start)
    if line_end == -1:
        return len(text)
    pos = line_end + 1
    while pos < len(text):
        end = text.find("\n", pos)
        line = text[pos:] if end == -1 else text[pos:end]
        if line.strip().rstrip(";").strip() == term or line.strip() == term:
            return len(text) if end == -1 else end + 1
        if end == -1:
            return len(text)
        pos = end + 1
    return len(text)

def _skip_prefixed_string(text: str, i: int, spec: LangSpec) -> int | None:
    """رشته‌های پیشونددار/خام خاص هر زبان؛ None یعنی اینجا رشته‌ای نیست."""
    features = spec.features
    at_word_start = i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_")
    if (
        "dart_raw" in features
        and at_word_start
        and text[i] == "r"
        and i + 1 < len(text)
        and text[i + 1] in "\"'"
    ):
        quote = text[i + 1]
        if text.startswith(quote * 3, i + 1):
            end = text.find(quote * 3, i + 4)
            return len(text) if end == -1 else end + 3
        end = text.find(quote, i + 2)
        line_end = _line_end(text, i)
        if end == -1 or end > line_end:
            return line_end
        return end + 1
    if "d_raw" in features and at_word_start and text.startswith(('r"', 'x"'), i):
        end = text.find('"', i + 2)
        return len(text) if end == -1 else end + 1
    if "d_raw" in features and at_word_start and text.startswith("q{", i):
        return _skip_delimited(text, i + 1)
    if "rust_raw" in features:
        match = _RUST_RAW_RE.match(text, i)
        if match:
            closer = '"' + match.group(1)
            end = text.find(closer, match.end())
            return len(text) if end == -1 else end + len(closer)
        if text.startswith(('b"', "b'"), i):
            return _skip_string(text, i + 1, spec)
    if "swift_raw" in features:
        match = _SWIFT_RAW_RE.match(text, i)
        if match and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_")):
            closer = '"' + match.group(1)
            end = text.find(closer, match.end())
            return len(text) if end == -1 else end + len(closer)
    if "cpp_raw" in features:
        match = _CPP_RAW_RE.match(text, i)
        if match:
            closer = ")" + match.group(1) + '"'
            end = text.find(closer, match.end())
            return len(text) if end == -1 else end + len(closer)
    if "csharp_strings" in features:
        if text.startswith('"""', i):
            quotes = len(text[i:]) - len(text[i:].lstrip('"'))
            closer = '"' * quotes
            end = text.find(closer, i + quotes)
            return len(text) if end == -1 else end + quotes
        if text.startswith('$"', i) and not text.startswith('$"""', i):
            cursor = i + 2
            while cursor < len(text):
                if text[cursor] == "\\":
                    cursor += 2
                    continue
                if text[cursor] == '"':
                    return cursor + 1
                if text[cursor] == "{" and not text.startswith("{{", cursor):
                    cursor = _skip_interp_expr(text, cursor + 1, spec)
                    continue
                if text[cursor] in "\r\n":
                    return cursor
                cursor += 1
            return len(text)
        verbatim = re.match(r'(?:\$@|@\$|@|\$)"', text[i:])
        if verbatim:
            start = i + verbatim.end()
            if text[i:].startswith(("@", "$@", "@$")):
                cursor = start
                while cursor < len(text):
                    if text[cursor] == '"':
                        if text.startswith('""', cursor):
                            cursor += 2
                            continue
                        return cursor + 1
                    cursor += 1
                return len(text)
            return _skip_string(text, start - 1, spec)
    if "powershell_here" in features and text.startswith(("@'", '@"'), i):
        closer = text[i + 1] + "@"
        end = text.find("\n" + closer, i + 2)
        return len(text) if end == -1 else end + 1 + len(closer)
    if "lua_long" in features:
        match = re.match(r"\[(=*)\[", text[i:])
        if match:
            closer = "]" + match.group(1) + "]"
            end = text.find(closer, i + match.end())
            return len(text) if end == -1 else end + len(closer)
    if "nix_indented" in features and text.startswith("''", i):
        end = text.find("''", i + 2)
        return len(text) if end == -1 else end + 2
    if "perl_q" in features:
        match = _PERL_Q_RE.match(text, i)
        if match and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_$@%")):
            return _skip_delimited(text, i + match.end())
    if "ruby_percent" in features and text[i] == "%":
        match = _RUBY_PERCENT_RE.match(text, i)
        if match and (i == 0 or text[i - 1] in " \t\n=([,;"):
            return _skip_delimited(text, i + match.end() - 1)
    return None

_DELIM_PAIRS = {"(": ")", "[": "]", "{": "}", "<": ">"}

def _skip_delimited(text: str, start: int) -> int:
    """q{...} / %w[...] و مانند آن؛ start روی جداکنندهٔ آغازین است."""
    if start >= len(text):
        return len(text)
    opener = text[start]
    closer = _DELIM_PAIRS.get(opener, opener)
    depth = 1
    cursor = start + 1
    while cursor < len(text):
        char = text[cursor]
        if char == "\\":
            cursor += 2
            continue
        if opener != closer and char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return cursor + 1
        cursor += 1
    return len(text)

def _skip_js_regex(text: str, start: int) -> int:
    cursor = start + 1
    in_class = False
    while cursor < len(text):
        char = text[cursor]
        if char == "\\":
            cursor += 2
            continue
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "/" and not in_class:
            cursor += 1
            while cursor < len(text) and text[cursor].isalpha():
                cursor += 1
            return cursor
        elif char == "\n":
            return cursor
        cursor += 1
    return len(text)

_REGEX_ALLOWED_AFTER = frozenset("(,=:[!&|?{};+-*%<>^~")
_REGEX_KEYWORDS = frozenset(
    {"return", "typeof", "instanceof", "in", "of", "new", "delete", "void", "case",
     "do", "else", "yield", "await", "throw"}
)

def find_comment_spans(text: str, spec: LangSpec) -> list[Span]:
    """بازه‌های کامنت را پیدا می‌کند و رشته‌ها را نادیده می‌گیرد."""
    if spec is SHELL:
        return _find_comment_spans_shell(text)
    spans: list[Span] = []
    prev = ""
    prev_word = ""
    i, n = 0, len(text)
    pod_active = False

    while i < n:
        char = text[i]
        if char in "\r\n":
            prev = ""
            prev_word = ""
            i += 1
            continue

        line_start = prev in ("", " ", "\t") and _at_line_start(text, i)

        if "pod_blocks" in spec.features and line_start:
            if _DATA_END_RE.match(text, i):
                break
            if not pod_active and _POD_START_RE.match(text, i):
                pod_active = True
            elif pod_active and _POD_END_RE.match(text, i):
                pod_active = False
                i = _line_end(text, i)
                continue
            if pod_active:
                i = _line_end(text, i)
                continue

        if "heredocs" in spec.features and text.startswith("<<", i):
            match = _HEREDOC_RE.match(text, i)
            if match:
                i = _skip_heredoc_body(text, match.end(), match.group(2))
                prev = ""
                continue

        if "zig_multiline" in spec.features and line_start and text.startswith("\\\\", i):
            i = _line_end(text, i)
            prev = '"'
            prev_word = ""
            continue

        prefixed = _skip_prefixed_string(text, i, spec)
        if prefixed is not None:
            i = prefixed
            prev = '"'
            prev_word = ""
            continue

        if char in spec.strings and _is_string_start(text, i, spec, prev):
            i = _skip_string(text, i, spec)
            prev = '"'
            prev_word = ""
            continue

        if (
            "js_regex" in spec.features
            and char == "/"
            and not text.startswith(("//", "/*"), i)
            and (prev in _REGEX_ALLOWED_AFTER or prev == "" or prev_word in _REGEX_KEYWORDS)
        ):
            i = _skip_js_regex(text, i)
            prev = "/"
            prev_word = ""
            continue

        at_boundary = i == 0 or text[i - 1] in spec.boundary_chars or text[i - 1] in "\r\n"
        if (
            spec.hash_is_comment
            and char == "#"
            and (not spec.comment_needs_boundary or at_boundary)
            and not ("php_attributes" in spec.features and text.startswith("#[", i))
        ):
            end = _line_end(text, i)
            spans.append((i, end))
            i = end
            prev = ""
            continue

        matched = False
        for opener, closer in sorted(spec.block_tokens, key=lambda pair: -len(pair[0])):
            if text.startswith(opener, i):
                if opener == "{" and text.startswith("{$", i):
                    break
                end = _find_block_end(
                    text, i, opener, closer,
                    spec.nested_blocks or opener == "/+",
                )
                spans.append((i, end))
                i = end
                prev = closer[-1]
                prev_word = ""
                matched = True
                break
        if matched:
            continue

        for token in spec.line_start_tokens:
            if line_start and text.startswith(token, i):
                if "rst_guard" in spec.features and _is_rst_directive(text, i):
                    break
                end = _line_end(text, i)
                spans.append((i, end))
                i = end
                prev = ""
                matched = True
                break
        if matched:
            continue

        for token in sorted(spec.line_tokens, key=len, reverse=True):
            if text.startswith(token, i) and (
                not spec.comment_needs_boundary or at_boundary
            ):
                end = _line_end(text, i)
                spans.append((i, end))
                i = end
                prev = ""
                matched = True
                break
        if matched:
            continue

        if char.isalnum() or char in "_$":
            prev_word = (prev_word + char)[-16:]
            prev = char
        elif char not in " \t":
            prev = char
            prev_word = ""
        i += 1

    return spans

def _at_line_start(text: str, i: int) -> bool:
    cursor = i - 1
    while cursor >= 0 and text[cursor] in " \t":
        cursor -= 1
    return cursor < 0 or text[cursor] in "\r\n"

_RST_DIRECTIVE_RE = re.compile(
    r"\.\.\s+(?:[\w-]+::|_|[\[\]|]|(?:image|figure|include|code-block|sourcecode|code|"
    r"literalinclude|note|warning|tip|important|caution|attention|danger|error|hint|"
    r"admonition|contents|toctree|math|raw|csv-table|list-table|glossary|index|only|"
    r"deprecated|versionadded|versionchanged|seealso|rubric|epigraph|highlights|pull-quote|"
    r"compound|container|topic|sidebar|line-block|parsed-literal|class|role|default-role|"
    r"meta|title|sectnum|header|footer|target-notes|footnotes|citations|substitution)\b)"
)

def _is_rst_directive(text: str, i: int) -> bool:
    return bool(_RST_DIRECTIVE_RE.match(text, i))

def _is_string_start(text: str, i: int, spec: LangSpec, prev: str) -> bool:
    char = text[i]
    if char == "'" and spec.apostrophe_literal:
        return False
    if "quotes_after_equals" in spec.features:
        cursor = i - 1
        while cursor >= 0 and text[cursor] in " \t":
            cursor -= 1
        return cursor >= 0 and text[cursor] == "="
    if char == "'":
        if (
            i > 0
            and text[i - 1].isdigit()
            and i + 1 < len(text)
            and text[i + 1].isdigit()
        ):
            return False
        if spec.char_literals and _looks_like_char_literal(text, i):
            return True
        if spec.single_quote_strings:
            return True
        if spec.char_literals:
            return False
    return True

def _looks_like_char_literal(text: str, i: int) -> bool:
    """'x' و '\\n' حرف‌اند؛ 'a (lifetime راست) و 1'000 جداکنندهٔ رقم نیستند."""
    if i > 0 and text[i - 1].isdigit() and i + 1 < len(text) and text[i + 1].isdigit():
        return False
    cursor = i + 1
    if cursor >= len(text) or text[cursor] in "\r\n":
        return False
    if text[cursor] == "\\":
        cursor += 2
        while cursor < len(text) and text[cursor] not in "'\r\n" and cursor - i <= 12:
            cursor += 1
    else:
        cursor += 1
    return cursor < len(text) and text[cursor] == "'" and cursor - i <= 12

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
    triple = quote * 3
    is_triple = bool(
        spec.triple_strings and quote in "\"'" and text.startswith(triple, start)
    )
    cursor = start + (3 if is_triple else 1)
    while cursor < len(text):
        char = text[cursor]
        if "swift_interp" in spec.features and text.startswith("\\(", cursor):
            cursor = _skip_interp_expr(text, cursor + 2, spec)
            continue
        if char == "\\" and "raw_backtick" not in spec.features:
            cursor += 2
            continue
        if is_triple and text.startswith(triple, cursor):
            return cursor + 3
        if not is_triple and char == quote:
            if "doubled_quote" in spec.features and text.startswith(quote * 2, cursor):
                cursor += 2
                continue
            return cursor + 1
        if char in "\r\n" and not is_triple and quote != "`":
            return cursor
        if (
            "dollar_interp" in spec.features
            and (quote != "'" or "dollar_interp_single" in spec.features)
            and text.startswith("${", cursor)
        ):
            cursor = _skip_interp_expr(text, cursor + 2, spec)
            continue
        if quote == "`" and text.startswith("${", cursor):
            cursor = _skip_interp_expr(text, cursor + 2, JS)
            continue
        cursor += 1
    return len(text)

def _skip_interp_expr(text: str, start: int, spec: LangSpec) -> int:
    """عبارت داخل ${...} / \\(...) / {...}؛ رشته و کامنت تودرتو امن است."""
    depth = 1
    parens = 0
    cursor = start
    while cursor < len(text) and depth > 0:
        char = text[cursor]
        if text.startswith("//", cursor):
            cursor = _line_end(text, cursor)
            continue
        if text.startswith("/*", cursor):
            cursor = _find_block_end(text, cursor, "/*", "*/", spec.nested_blocks)
            continue
        if char in spec.strings and _is_string_start(text, cursor, spec, ""):
            cursor = _skip_string(text, cursor, spec)
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return cursor + 1
        elif char == "(":
            parens += 1
        elif char == ")":
            if parens:
                parens -= 1
            elif "swift_interp" in spec.features and depth == 1:
                return cursor + 1
        cursor += 1
    return cursor

def _skip_template_expr(text: str, start: int) -> int:
    return _skip_interp_expr(text, start, JS)

def _split_lines(text: str) -> list[tuple[int, str, str]]:
    """(offset, body, ending) برای هر خط؛ CRLF/CR/LF دقیق حفظ می‌شود."""
    lines: list[tuple[int, str, str]] = []
    pos = 0
    for match in re.finditer(r"\r\n|\r|\n", text):
        lines.append((pos, text[pos : match.start()], match.group(0)))
        pos = match.end()
    if pos < len(text) or not lines:
        lines.append((pos, text[pos:], ""))
    return lines

def apply_spans(
    text: str,
    spans: list[Span],
    *,
    mode: CommentMode,
    drop_empty_lines: bool,
    protected_lines: frozenset[int] = frozenset(),
) -> tuple[str, int]:
    """بازه‌های کامنت را حذف می‌کند؛ پایان‌خط و فاصلهٔ جداکنندهٔ توکن حفظ می‌شود."""
    if not spans:
        return text, 0

    lines = _split_lines(text)
    starts = [line[0] for line in lines]

    def locate(offset: int) -> tuple[int, int]:
        low, high = 0, len(starts) - 1
        while low < high:
            mid = (low + high + 1) // 2
            if starts[mid] <= offset:
                low = mid
            else:
                high = mid - 1
        return low, offset - starts[low]

    drop: set[int] = set()
    cuts: dict[int, list[tuple[int, int]]] = {}
    applied = 0

    for span_start, span_end in sorted(set(spans)):
        first_row, first_col = locate(span_start)
        last_row, last_col = locate(max(span_start, span_end - 1))
        if first_row in protected_lines:
            continue
        span_applied = False
        for row in range(first_row, last_row + 1):
            if row in protected_lines:
                continue
            body = lines[row][1]
            low = first_col if row == first_row else 0
            high = min(last_col + 1, len(body)) if row == last_row else len(body)
            if span_end <= starts[row] + len(body) and row == last_row:
                high = min(span_end - starts[row], len(body))
            if high < low:
                continue
            keeps_before = body[:low].strip()
            keeps_after = body[high:].strip()
            if not keeps_before and not keeps_after:
                if drop_empty_lines:
                    drop.add(row)
                else:
                    cuts.setdefault(row, []).append((0, len(body)))
                span_applied = True
                continue
            if mode is CommentMode.ALL:
                cuts.setdefault(row, []).append((low, high))
                span_applied = True
        if span_applied:
            applied += 1

    if not drop and not cuts:
        return text, 0

    out: list[str] = []
    for row, (_offset, body, ending) in enumerate(lines):
        if row in drop:
            continue
        if row in cuts:
            updated = body
            for low, high in sorted(cuts[row], reverse=True):
                before = updated[:low]
                after = updated[high:]
                joiner = ""
                if (
                    before
                    and after
                    and (before[-1].isalnum() or before[-1] in "_$")
                    and (after[0].isalnum() or after[0] in "_$")
                ):
                    joiner = " "
                updated = before + joiner + after
            updated = updated.rstrip()
            if not updated.strip() and drop_empty_lines:
                continue
            out.append(updated + ending)
            continue
        out.append(body + ending)

    return "".join(out), applied

_CODING_COOKIE = re.compile(r"^#.*?coding[:=]\s*([-\w.]+)")

def _header_lines(text: str) -> set[int]:
    protected: set[int] = set()
    for index, line in enumerate(text.splitlines()[:2]):
        stripped = line.lstrip()
        if stripped.startswith("#!") or _CODING_COOKIE.match(stripped):
            protected.add(index)
    return protected

def _offset(lines: list[str], position: tuple[int, int]) -> int:
    row, col = position
    if row <= 0:
        return 0
    return sum(len(line) for line in lines[: row - 1]) + col

def strip_python(
    text: str, *, keep_docstrings: bool, drop_empty_lines: bool, mode: CommentMode
) -> tuple[str, int]:
    """مسیر ویژه پایتون: توکن‌محور و بدون دست‌زدن به بقیه متن."""
    protected = _header_lines(text)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return apply_spans(
            text,
            _drop_directive_spans(text, find_comment_spans(text, PYTHON)),
            mode=mode,
            drop_empty_lines=drop_empty_lines,
            protected_lines=frozenset(protected),
        )

    lines = text.splitlines(keepends=True)
    spans: list[Span] = []
    for token in tokens:
        if token.type == tokenize.COMMENT:
            spans.append((_offset(lines, token.start), _offset(lines, token.end)))

    replaced = 0
    if not keep_docstrings:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None:
            sole: list[Span] = []
            ordinary: list[Span] = []
            for node in ast.walk(tree):
                for _field_name, value in ast.iter_fields(node):
                    if not isinstance(value, list):
                        continue
                    for child in value:
                        if not (
                            isinstance(child, ast.Expr)
                            and isinstance(child.value, ast.Constant)
                            and isinstance(child.value.value, str)
                        ):
                            continue
                        start = _offset(lines, (child.lineno, child.col_offset))
                        end = _offset(
                            lines,
                            (child.end_lineno or child.lineno, child.end_col_offset or 0),
                        )
                        line_body = lines[child.lineno - 1]
                        inline_suite = (
                            ":" in line_body[: child.col_offset]
                            or ";" in line_body[child.end_col_offset or 0 :]
                        )
                        if len(value) == 1 or inline_suite:
                            sole.append((start, end))
                        else:
                            ordinary.append((start, end))
            spans.extend(ordinary)
            if sole:
                intermediate = text
                for start, end in sorted(set(sole), reverse=True):
                    intermediate = intermediate[:start] + "pass" + intermediate[end:]
                    replaced += 1
                final, final_changes = strip_python(
                    intermediate,
                    keep_docstrings=False,
                    drop_empty_lines=drop_empty_lines,
                    mode=mode,
                )
                return final, final_changes + replaced

    return apply_spans(
        text,
        _drop_directive_spans(text, sorted(set(spans))),
        mode=mode,
        drop_empty_lines=drop_empty_lines,
        protected_lines=frozenset(protected),
    )

_DIRECTIVE_RE = re.compile(
    r"^(?:"
    r"noqa\b|nosec\b|nosemgrep\b|type:\s*(?:ignore\b|\S)|pragma:|fmt:|yapf:|isort:|"
    r"mypy:|pyright:|pytype:|pylint:|flake8:|ruff:|coverage:|cspell:|spellchecker:|"
    r"eslint(?:-(?:disable|enable|env)\b|\s|:)|@?ts-(?:ignore|expect-error|nocheck|check)\b|"
    r"@?(?:no)?flow\b|prettier-ignore\b|stylelint-(?:disable|enable)\b|"
    r"tslint:(?:disable|enable)\b|deno-lint-ignore\b|biome-ignore\b|oxlint-|"
    r"markdownlint-(?:disable|enable|configure)\b|global\b|exported\b|"
    r"(?:turbopackIgnore|webpack(?:Ignore|ChunkName|Prefetch|Preload|Mode|Include|"
    r"Exclude|Exports|FetchPriority)|vite-ignore|__PURE__|__NO_SIDE_EFFECTS__)"
    r"(?=\s*(?::|\*/|$))|(?:istanbul|c8|v8)\s+ignore\b|node:coverage\b|"
    r"sourceMappingURL=|sourceURL=|jest-environment\b|vitest-environment\b|"
    r"jsx(?:ImportSource|Runtime|Frag)?\b|"
    r"ignore:|ignore_for_file:|go:(?:generate|build|embed|linkname)\b|\+build\b|"
    r"export\s+[A-Z_]|shellcheck\b|hadolint\s+ignore\b|yamllint\b|ansible-lint\b|"
    r"checkov:skip\b|tfsec:ignore\b|trivy:ignore\b|gitleaks:allow\b|"
    r"clang-format\s+(?:off|on)\b|NOLINT\b|IWYU\s+pragma\b|cppcheck-suppress\b|"
    r"rubocop:(?:disable|enable)\b|standardrb:|frozen_string_literal:|"
    r"shareable_constant_value:|swiftlint:(?:disable|enable)\b|swiftformat:|"
    r"ktlint-(?:disable|enable)\b|detekt:|phpstan-ignore\b|psalm-suppress\b|"
    r"phpcs:(?:disable|enable|ignore)\b|golangci|staticcheck|revive:(?:disable|enable)\b|"
    r"gosec\b|rustfmt::skip\b|clippy::|region\b|endregion\b|"
    r"SPDX-License-Identifier:|@?license\b|@?preserve\b|@?copyright\b|"
    r"vim:|vi:|ex:|-\*-|coding[:=]|"
    r"Code generated\b.*\bDO NOT EDIT\b"
    r")",
    re.IGNORECASE,
)
_COMMENT_PREFIX_RE = re.compile(r"^[\s#/*;%\-<!@]+")
_SPECIAL_DIRECTIVE_PREFIXES = (
    "{-#", "{$", "(*$", "/*+", "/*!", "<!--[if", "#region", "#endregion",
    "#pragma", "#requires", "#define", "#undef", "#if", "#ifdef", "#ifndef",
    "#elif", "#else", "#endif", "#include", "#error", "#warning", "#line",
)

def is_functional_directive(comment_text: str) -> bool:
    """آیا این کامنت دایرکتیو عملکردی ابزارهاست و باید بماند؟"""
    stripped = comment_text.lstrip()
    if stripped.lower().startswith(_SPECIAL_DIRECTIVE_PREFIXES):
        return True
    body = _COMMENT_PREFIX_RE.sub("", comment_text, count=1)
    return bool(_DIRECTIVE_RE.match(body))

def _drop_directive_spans(text: str, spans: list[Span]) -> list[Span]:
    return [span for span in spans if not is_functional_directive(text[span[0] : span[1]])]

_TS_DIRECTIVE = re.compile(r"\s*///\s*<(?:reference|amd-module|amd-dependency|lib-reference)\b")
_TS_SUFFIXES = frozenset({".ts", ".tsx", ".mts", ".cts"})
_PS_SUFFIXES = frozenset({".ps1", ".psm1", ".psd1", ".ps1xml"})

def _protected_directive_lines(text: str, path: Path | None) -> frozenset[int]:
    """خطوطی که ظاهر کامنت دارند اما حذفشان کد را می‌شکند."""
    lines = text.splitlines()
    protected: set[int] = set()
    if lines and lines[0].startswith("#!"):
        protected.add(0)
    suffix = path.suffix.lower() if path else ""
    if suffix in _TS_SUFFIXES:
        for index, line in enumerate(lines):
            if _TS_DIRECTIVE.match(line):
                protected.add(index)
    if suffix in _PS_SUFFIXES:
        for index, line in enumerate(lines):
            if line.lstrip().lower().startswith("#requires"):
                protected.add(index)
    return frozenset(protected)

class CommentTool(Tool):
    name = "comments"
    title = "حذف کامنت"
    description = "کامنت‌های کد را برای همهٔ فرمت‌های شناخته‌شده به‌صورت امن حذف می‌کند"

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
        spec = spec_for(path, text) if path else _spec_from_shebang(text)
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
    """گزارش پوشش: پسوندهای کامنت‌دار، بدون کامنت، نام‌های ویژه و دودویی‌ها."""
    from ..Core.Kinds import BINARY_EXTENSIONS, PLAIN_TEXT_EXTENSIONS, supported_filenames

    supported = set(_LANG_BY_SUFFIX) | {".m"}
    no_comment = sorted(NO_COMMENT_EXTENSIONS)
    return {
        "language_families": sorted(
            {spec.name for spec in _LANG_BY_SUFFIX.values()}
            | {s.name for s in _LANG_BY_NAME.values()}
            | {PYTHON.name, MATLAB.name, BLADE.name}
        ),
        "extension_count": len(supported),
        "special_names": sorted(supported_filenames()),
        "comment_aware": sorted(supported),
        "no_comment": no_comment,
        "text_only": no_comment,
        "text_extensions": sorted(PLAIN_TEXT_EXTENSIONS),
        "binary_extensions": sorted(BINARY_EXTENSIONS),
    }

def supported_languages() -> list[str]:
    families = coverage_report()["language_families"]
    assert isinstance(families, list)
    return [str(family) for family in families]

__all__ = [
    "AHK",
    "BLADE",
    "HASH",
    "JS",
    "MATLAB",
    "NO_COMMENT_EXTENSIONS",
    "POWERSHELL",
    "RUBY",
    "SHELL",
    "TOML_YAML",
    "CommentMode",
    "CommentTool",
    "LangSpec",
    "apply_spans",
    "coverage_report",
    "find_comment_spans",
    "is_functional_directive",
    "spec_for",
    "strip_python",
    "supported_languages",
]

_map(_spec("Smalltalk", block_tokens=(('"', '"'),), strings=("'",)), "st")
_map(FORTH, "forth fth")
_map(_spec("APL", line_tokens=("⍝",), strings=("'",)), "apl")
_map(_spec("J", line_start_tokens=("NB. ",), strings=("'",)), "ijs")
_map(_spec("Mojo", hash_is_comment=True, strings=('"', "'"), triple_strings=True), "mojo")
_map(HASH, "mod")
_map(_spec("PostScript", line_tokens=("%",), strings=()), "pfa")

NO_COMMENT_FILENAMES: frozenset[str] = frozenset(
    {
        "license", "licence", "copying", "notice", "changelog", "changes", "history",
        "news", "readme", "authors", "contributors", "codeowners", "version", "install",
        "todo", ".bazelversion", ".gitkeep", ".keep", ".node-version", ".nvmrc",
        ".python-version", ".ruby-version", ".tool-versions", ".watchmanconfig",
    }
)

_map(HASH, "smali co")
_map(GRAPHQL, "gqlm")
_map(_spec("HTTP", line_tokens=("#", "//"), strings=('"',)), "http")
_map(HTML, "manifest")
_map(TOML_YAML, "openapi raml")
_map(PERCENT, "eps")

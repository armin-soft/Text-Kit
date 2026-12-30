"""رجیستری انواع فایل — تشخیص نوع از روی نام/پسوند، بدون I/O.

یک منبع حقیقت واحد برای فرمت‌های متنی، فرمت‌های دودویی شناخته‌شده،
نام‌های ویژهٔ بدون پسوند (Makefile، Dockerfile، Gemfile…) و نام‌های
نقطه‌ای (.gitignore، .env، .editorconfig…). هر پسوند متنی یا در
``Text_Kit.Tools.Comments`` نگاشت کامنت دارد یا صریحاً در فهرست
«بدون کامنت» همان ماژول است؛ تست‌ها این پوشش کامل را تضمین می‌کنند.

پسوند ناشناخته به‌معنای دودویی نیست: ابزارهای غیرکامنتی آن را با
کاوش محتوایی (بایت صفر و نویسه‌های کنترلی) بررسی می‌کنند تا هر فایل
متنی با هر پسوندی پردازش شود، ولی فایل دودویی هرگز دست نخورد.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

def _ext(*groups: str) -> frozenset[str]:
    out: set[str] = set()
    for group in groups:
        for item in group.split():
            out.add(item if item.startswith(".") else f".{item}")
    return frozenset(out)

_DOCS = _ext(
    "txt text log err trace nfo diz ans asc me 1st md markdown mdx mdown mkd mkdn mdwn mdtxt "
    "mdtext rst rest rtxt adoc asciidoc ad org textile wiki creole mediawiki pod rdoc tex latex "
    "ltx sty bib bst dtx ins typ typst texi texinfo info man troff groff rtf qmd rmd ipynb "
    "1 2 3 4 5 6 7 8 9 lrc"
)
_MARKUP = _ext(
    "html htm xhtml shtml xml xsd xsl xslt svg rss atom plist opml kml gpx osm wxml axml xaml "
    "storyboard xib entitlements resx nuspec wxs wxi csproj vbproj fsproj vcxproj filters props "
    "targets config aspx ascx asmx ashx master sitemap wsdl wadl rng sch dtd ent xmp mxml fxml "
    "qml qrc ui glade css scss sass less styl postcss pcss vue svelte astro erb rhtml haml slim "
    "pug jade ejs eta hbs handlebars mustache njk nunjucks jinja jinja2 j2 twig liquid razor "
    "cshtml vbhtml asp jsp jspf tag gsp vm vtl ftl ftlh swig tpl volt latte dust soy hamlc slm "
    "skim emblem dtml pt cpt zpt mako heex eex leex marko riot"
)
_DATA = _ext(
    "json jsonc json5 jsonl ndjson geojson topojson har webmanifest jsonld mcmeta xcstrings "
    "code-workspace sublime-project sublime-settings yaml yml toml ini cfg conf properties env "
    "editorconfig gitignore gitattributes gitmodules dockerignore npmrc babelrc eslintrc "
    "prettierrc csv tsv psv ssv dif tab arff ics vcf srt vtt ass ssa sbv m3u m3u8 pls cue reg "
    "inf iss nsi nsh strings pbxproj xcconfig modulemap godot tscn tres import lock sum avsc "
    "sln user pri pro smali co gqlm http manifest openapi raml eps qmltypes workflow desktop directory rules hwdb service timer socket mount "
    "automount path slice scope target device nspawn link netdev network nmconnection preseed ks"
)
_CODE = _ext(
    "py pyw pyi pyx pxd ipy rpy tac wsgi spec js mjs cjs jsx ts mts cts tsx coffee litcoffee "
    "iced cjsx ls rb rake gemspec ru rabl jbuilder mspec podspec thor irbrc php php3 php4 php5 "
    "php7 php8 phps phtml ctp pl pm t raku rakumod rakutest nqp pod6 lua p8 r jl go rs swift "
    "kt kts ktm java scala sc groovy gvy gy gsh gradle clj cljs cljc cljx edn boot scm ss rkt "
    "rktl rktd lisp lsp el fnl hy janet carp ex exs erl hrl es escript xrl yrl lfe gleam hs "
    "lhs hsc purs elm ml mli mly mll fs fsx fsi fsscript nim nims nimble cr ecr d di zig zir "
    "v vv vsh sol move cairo noir fe vy vyper tact func c h cc cpp cxx hpp hxx hh cu cuh metal "
    "cl ispc cs csx cake m mm dart adb ads ada gpr vb vbs bas cls frm ctl dsr pag vba pas pp "
    "inc dpr dpk lpr f f77 f90 f95 f03 f08 f18 for ftn cob cbl cobol cpy asm s nasm gas odin "
    "jakt carbon vale bend moon teal tl hx hxsl gs gjs res rei idr idr2 lidr agda lagda lean "
    "koka dafny dfy coq thy sml sig fun lex yacc l y rl ragel g g4 pegjs peg ohm pest lalrpop "
    "ebnf bnf abnf gql graphql gqls proto thrift capnp fbs msg srv action idl aidl webidl wit "
    "smithy cue dhall jsonnet libsonnet hcl tf tfvars nomad star sky bzl bazel nix rego opa "
    "yul huff gd gdscript vala vapi st forth fth apl bqn uiua ijs mojo roc mod shader gdshader glsl vert frag geom comp tesc tese mesh task rgen "
    "rint rahit rchit rmiss rcall hlsl cg cginc compute wgsl vhd vhdl sv svh vh ucf qsf xdc "
    "sdc tcl tk exp awk gawk mawk nawk sed m4 am ac in cmake mk mak meson ninja gn gni"
)
_SHELL = _ext(
    "sh bash zsh fish ksh csh tcsh ash dash mksh pdksh rc shell command tool ps1 psm1 psd1 "
    "ps1xml psc1 pssc cdxml bat cmd btm ahk ahk2 au3 applescript bats zunit envrc just"
)
_DB = _ext(
    "sql psql mysql pgsql plsql pls pks pkb ddl dml hql q cql cypher cyp sparql rq prisma dbml "
    "dax pq mquery"
)
_MISC = _ext(
    "pem crt cer key pub sha256 sha512 sha1 md5 po pot diff patch rej orig hex ihex srec "
    "mot s19 s28 s37 lst map sym dxf gltf wkt graphml gml dot gv puml plantuml mmd mermaid d2 "
    "bpmn dmn xmi uml sysml feature story robot resource bdf fea glyphs sfd abc ly ily ovf pfa "
    "musicxml mei kern krn mscx rpp mdl nb wl wls sage gap mag singular sps sas do ado fasta fa "
    "fastq fq sam bed gff gff3 gtf bedgraph wig narrowpeak broadpeak mol sdf cif xyz mol2 pqr "
    "gro top itp mdp mtl off vot ttml dfxp"
)

PLAIN_TEXT_EXTENSIONS: frozenset[str] = _DOCS | _MARKUP | _DATA | _CODE | _SHELL | _DB | _MISC

BINARY_EXTENSIONS: frozenset[str] = _ext(
    "png jpg jpeg gif bmp ico cur webp avif tiff tif heic heif psd ai indd sketch fig xd mp4 avi "
    "mov wmv flv mkv webm m4v mpg mpeg 3gp 3g2 m2ts vob ogv f4v rm rmvb asf divx mp3 wav ogg "
    "flac m4a wma aac opus mid midi aif aiff au ra wv ape shn dts ac3 amr awb zip tar gz bz2 "
    "7z rar xz zst lz4 lzma cab iso img dmg vmdk vdi qcow2 jar war ear whl egg gem nupkg "
    "snupkg vsix crx xpi mar pdf doc docx xls xlsx ppt pptx odt ods odp ott ots otp epub mobi "
    "azw azw3 kfx lit pdb cbr cbz exe dll so dylib bin dat class o a lib pyc pyo pyd wasm node "
    "db sqlite sqlite3 mdb accdb rdb parquet avro orc feather pkl pickle npy npz h5 hdf5 mat "
    "sav dta por sas7bdat ttf otf woff woff2 eot fon dwg blend fbx glb usd usdz max ma mb c4d "
    "lwo skp rvt nwd torrent pak deb rpm apk ipa msi pkg run appimage flatpak snap mo gmo qm "
    "ocx sys drv vxd com scr cpl mui bpl dpl dcu suo scpt mxl mscz als flp bam cram fits "
    "slx mldatx swp swo core dump vhdx ova swf fla xcf ora kra clip pdn afphoto afdesign afpub ztl zpr spp sbsar unitypackage uasset umap wad bsp dem gba gbc nds 3ds nsp xci wbfs nes smc sfc gen gg sms pce d64 t64 prg tap tzx dsk adf hdf qcow box dfont ttc otc pfb cid mxf vro fli flc aifc caf arj lzh ace zoo arc alz dgc kgb lha lzx rz sz s7z afa b1 bh car cfs dar dd gca ha hki ice paq pea pim pit qda rk sda sea sen sfx shk sit sitx sqx tgz tbz2 txz uca uha wim swm esd xar xp3 z zpaq zz"
)

COMPOUND_TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {".blade.php", ".d.ts", ".gradle.kts", ".cmake.in", ".tf.json", ".tfvars.json"}
)
COMPOUND_BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tar.lz4", ".min.js", ".min.css",
        ".js.map", ".css.map",
    }
)

SPECIAL_FILENAMES: dict[str, str] = {
    "makefile": "makefile",
    "gnumakefile": "makefile",
    "bsdmakefile": "makefile",
    "dockerfile": "dockerfile",
    "containerfile": "dockerfile",
    "cmakelists.txt": "cmake",
    "meson.build": "meson",
    "meson_options.txt": "meson",
    "rakefile": "ruby",
    "gemfile": "ruby",
    "guardfile": "ruby",
    "capfile": "ruby",
    "podfile": "ruby",
    "fastfile": "ruby",
    "appfile": "ruby",
    "matchfile": "ruby",
    "pluginfile": "ruby",
    "brewfile": "ruby",
    "vagrantfile": "ruby",
    "berksfile": "ruby",
    "cheffile": "ruby",
    "thorfile": "ruby",
    "puppetfile": "ruby",
    "deliverfile": "ruby",
    "snapfile": "ruby",
    "gymfile": "ruby",
    "scanfile": "ruby",
    "jenkinsfile": "groovy",
    "justfile": "just",
    ".justfile": "just",
    "taskfile": "yaml",
    "procfile": "procfile",
    "build": "bazel",
    "build.bazel": "bazel",
    "workspace": "bazel",
    "workspace.bazel": "bazel",
    "module.bazel": "bazel",
    "pipfile": "toml",
    "go.mod": "gomod",
    "go.work": "gomod",
    "sconstruct": "python",
    "sconscript": "python",
    "wscript": "python",
    "license": "plain",
    "licence": "plain",
    "copying": "plain",
    "notice": "plain",
    "changelog": "plain",
    "changes": "plain",
    "history": "plain",
    "news": "plain",
    "readme": "plain",
    "authors": "plain",
    "contributors": "plain",
    "codeowners": "plain",
    "version": "plain",
    "install": "plain",
    "todo": "plain",
    "manifest.in": "plain",
}

TEXT_FILENAMES: frozenset[str] = frozenset(
    {
        ".gitignore", ".gitattributes", ".gitmodules", ".dockerignore", ".helmignore",
        ".npmignore", ".eslintignore", ".prettierignore", ".stylelintignore", ".babelignore",
        ".hgignore", ".tfignore", ".gcloudignore", ".containerignore", ".editorconfig",
        ".npmrc", ".yarnrc", ".babelrc", ".eslintrc", ".prettierrc", ".stylelintrc",
        ".browserslistrc", ".nvmrc", ".node-version", ".python-version", ".ruby-version",
        ".tool-versions", ".bashrc", ".bash_profile", ".bash_aliases", ".zshrc", ".zshenv",
        ".zprofile", ".profile", ".vimrc", ".gvimrc", ".tmux.conf", ".clang-format",
        ".clang-tidy", ".coveragerc", ".pylintrc", ".flake8", ".isort.cfg", ".env",
        ".env.example", ".env.sample", ".env.template", ".mailmap", ".git-blame-ignore-revs",
        ".gitkeep", ".keep", ".envrc", ".inputrc", ".screenrc", ".curlrc", ".wgetrc",
        ".gemrc", ".irbrc", ".pryrc", ".psqlrc", ".my.cnf", ".sqliterc", ".condarc",
        ".bowerrc", ".watchmanconfig", ".flowconfig", ".buckconfig", ".bazelrc",
        ".bazelversion", ".swiftformat",
    }
)

_PLAIN_PREFIXES = (
    "license", "licence", "copying", "notice", "readme", "changelog", "authors",
    "contributors", "codeowners", "history", "news", "todo", "install",
)

@dataclass(frozen=True, slots=True)
class FileKind:
    kind: str
    extension: str
    is_text: bool

@lru_cache(maxsize=8192)
def classify(path: Path) -> FileKind:
    """نوع فایل را بدون I/O تعیین می‌کند."""
    name = path.name.lower()
    suffixes = [s.lower() for s in path.suffixes]
    suffix = suffixes[-1] if suffixes else ""
    compound = "".join(suffixes[-2:]) if len(suffixes) >= 2 else ""

    if name in SPECIAL_FILENAMES:
        return FileKind(SPECIAL_FILENAMES[name], "", True)
    if name in TEXT_FILENAMES:
        return FileKind("text", name, True)
    if name.startswith((".env.", "dockerfile.", "containerfile.", "makefile.", "procfile.")):
        return FileKind("text", name, True)
    if name.endswith((".dockerfile", ".containerfile")):
        return FileKind("dockerfile", ".dockerfile", True)
    if compound in COMPOUND_BINARY_EXTENSIONS or suffix in BINARY_EXTENSIONS:
        return FileKind("binary", compound or suffix, False)
    if any(
        name == prefix or name.startswith((f"{prefix}.", f"{prefix}-", f"{prefix}_"))
        for prefix in _PLAIN_PREFIXES
    ):
        return FileKind("plain", suffix, True)
    if compound in COMPOUND_TEXT_EXTENSIONS:
        return FileKind("text", suffix, True)
    if suffix in PLAIN_TEXT_EXTENSIONS:
        return FileKind("text", suffix, True)
    if suffix in BINARY_EXTENSIONS:
        return FileKind("binary", suffix, False)
    if not suffix:
        return FileKind("unknown", "", False)
    return FileKind("unknown", suffix, False)

def is_known_text(path: Path) -> bool:
    return classify(path).is_text

def is_binary_extension(path: Path) -> bool:
    return classify(path).kind == "binary"

def supported_extensions() -> frozenset[str]:
    return PLAIN_TEXT_EXTENSIONS

def supported_filenames() -> frozenset[str]:
    return frozenset(SPECIAL_FILENAMES) | TEXT_FILENAMES

__all__ = [
    "BINARY_EXTENSIONS",
    "COMPOUND_BINARY_EXTENSIONS",
    "COMPOUND_TEXT_EXTENSIONS",
    "PLAIN_TEXT_EXTENSIONS",
    "SPECIAL_FILENAMES",
    "TEXT_FILENAMES",
    "FileKind",
    "classify",
    "is_binary_extension",
    "is_known_text",
    "supported_extensions",
    "supported_filenames",
]

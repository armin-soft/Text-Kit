#!/usr/bin/env bash
# ============================================================================
#  TextKit 13.1 — Universal Launcher
#  One file to install, run, and maintain everything.
#
#  Usage:
#     ./Run.sh                Interactive menu (recommended)
#     ./Run.sh setup          Create/repair the virtual environment
#     ./Run.sh auto  [path]   Run ALL tools automatically, NO backup files
#     ./Run.sh all   [path]   Run ALL tools (asks about dry-run/backup)
#     ./Run.sh info           Show capabilities & coverage
#     ./Run.sh tui   [path]   Full-screen interface
#     ./Run.sh test           Run the test suite
#     ./Run.sh clean          Remove the virtual environment
#
#  Windows:  python Run.py     (same menu)
# ============================================================================
set -Eeuo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

VENV="$HERE/.venv"
PY="$VENV/bin/python"
PIP="$VENV/bin/pip"
TK="$VENV/bin/textkit"
REQ="$HERE/Requirements.txt"      # single source of dependencies
STAMP="$VENV/.requirements.stamp"   # last-installed copy of Requirements.txt
MIN_MAJOR=3
MIN_MINOR=11
W=62                      # inner content width of every box

# ── Palette ────────────────────────────────────────────────────────────────
if [ -t 1 ] && command -v tput >/dev/null 2>&1 && [ "$(tput colors 2>/dev/null || echo 0)" -ge 8 ]; then
  B=$'\e[1m'; D=$'\e[2m'; R=$'\e[0m'; IT=$'\e[3m'; RESULT_FD=3
  C=$'\e[38;5;105m'   # violet — borders
  G=$'\e[38;5;114m'   # green  — ok
  Y=$'\e[38;5;222m'   # amber  — warn
  E=$'\e[38;5;203m'   # red    — error
  M=$'\e[38;5;81m'    # cyan   — highlights
else
  B=""; D=""; R=""; IT=""; C=""; G=""; Y=""; E=""; M=""; RESULT_FD=3
fi

# ── Primitives ─────────────────────────────────────────────────────────────
pad_cell() { local s="${1-}"; printf '%s%*s' "$s" $(( W - ${#s} )) ""; }
top()  { printf '%s╭%s╮%s\n' "$C" "$(printf '─%.0s' $(seq 1 $((W + 2))))" "$R"; }
mid()  { printf '%s├%s┤%s\n' "$C" "$(printf '─%.0s' $(seq 1 $((W + 2))))" "$R"; }
bot()  { printf '%s╰%s╯%s\n' "$C" "$(printf '─%.0s' $(seq 1 $((W + 2))))" "$R"; }
row()  { printf '%s│%s %s %s│%s\n' "$C" "$R" "$(pad_cell "${1-}")" "$C" "$R"; }
rowc() { local t="$1" left=$(( (W - ${#1}) / 2 )); printf '%s│%s%*s%s%*s%s│%s\n' \
           "$C" "$R" $((left + 1)) "" "$t" $((W - left - ${#1} + 1)) "" "$C" "$R"; }
rule() { printf '%s%s%s\n' "$D" "$(printf '─%.0s' $(seq 1 $((W + 4))))" "$R"; }
say()  { printf '%s\n' "$*"; }
ok()   { printf '%s✔%s %s\n' "$G" "$R" "$*"; }
info_() { printf '%s•%s %s\n' "$M" "$R" "$*"; }
warn() { printf '%s▲%s %s\n' "$Y" "$R" "$*"; }
err()  { printf '%s✖%s %s\n' "$E" "$R" "$*" >&2; }
blank(){ printf '\n'; }

ask() {  # ask "question" "default(y/n)"
  local q="$1" def="${2:-n}" ans
  printf '%s%s%s [%s]: ' "$B" "$q" "$R" "$([ "$def" = y ] && echo "Y/n" || echo "y/N")"
  IFS= read -r ans || ans=""
  ans="${ans:-$def}"
  [[ "$ans" =~ ^[Yy] ]]
}

need_enter() { printf '\n%sPress Enter to return to the menu…%s' "$D" "$R"; IFS= read -r _ || true; }

# ── Header ─────────────────────────────────────────────────────────────────
venv_state() { [ -x "$TK" ] && printf 'ready' || printf 'not installed'; }

banner() {
  local py ver
  py="$(command -v python3 2>/dev/null || command -v python 2>/dev/null || echo '—')"
  ver="$("$py" -V 2>&1 | awk '{print $2}' || echo '—')"
  top
  rowc "T E X T K I T   1 3 . 1"
  rowc "text & code cleanup suite · 2026 edition"
  mid
  row "Workspace : ${HERE}"
  row "Python    : ${ver}   (${py})"
  row "Environment: $(venv_state)"
  bot
  blank
}

# ── Python discovery ───────────────────────────────────────────────────────
find_python() {
  local c
  for c in python3.14 python3.13 python3.12 python3.11 python3 python; do
    command -v "$c" >/dev/null 2>&1 || continue
    if "$c" -c "import sys; sys.exit(0 if sys.version_info >= ($MIN_MAJOR,$MIN_MINOR) else 1)" 2>/dev/null; then
      printf '%s' "$c"; return 0
    fi
  done
  return 1
}

ensure_python() {
  if PYTHON="$(find_python)"; then
    ok "Python detected: $($PYTHON -V 2>&1)"
    return 0
  fi
  err "Python ${MIN_MAJOR}.${MIN_MINOR}+ not found."
  say "   macOS        : brew install python@3.11"
  say "   Ubuntu/Debian: sudo apt install python3.11 python3.11-venv"
  say "   Windows      : https://www.python.org/downloads/"
  return 1
}

# ── Spinner for long tasks ─────────────────────────────────────────────────
spin() {                      # spin "message" command...
  local msg="$1"; shift
  local frames='⣾⣽⣻⢿⡿⣟⣯⣷' i=0 pid rc=0
  if [ ! -t 1 ]; then "$@"; return $?; fi
  "$@" & pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    printf '\r%s%s%s %s ' "$M" "${frames:i%8:1}" "$R" "$msg"
    i=$((i + 1)); sleep 0.08
  done
  wait "$pid" || rc=$?
  printf '\r\033[K'
  return $rc
}

# ── Install / repair / auto-update ─────────────────────────────────────────
reqs_stale() { [ ! -f "$STAMP" ] || ! cmp -s "$REQ" "$STAMP"; }

install_deps() {
  info_ "Installing dependencies (Requirements.txt: typer · rich · textual · regex · charset-normalizer)…"
  "$PIP" install -q --disable-pip-version-check --upgrade pip >/dev/null 2>&1 || true
  if ! spin "Installing packages" "$PIP" install -q --disable-pip-version-check -r "$REQ" -e "$HERE" >/dev/null 2>&1; then
    err "Installation failed. Re-run manually to see details:"
    say "   $PIP install -r \"$REQ\" -e \"$HERE\""
    return 1
  fi
  cp "$REQ" "$STAMP" 2>/dev/null || true
  ok "Dependencies installed"
}

setup() {
  ensure_python || return 1
  if [ ! -x "$PY" ]; then
    info_ "Creating virtual environment (.venv)…"
    spin "Creating virtual environment" "$PYTHON" -m venv "$VENV" || {
      err "Could not create the virtual environment (is python3-venv installed?)"; return 1; }
  fi
  ok "Virtual environment: $VENV"
  install_deps || return 1
  ok "Ready — launch with ./Run.sh"
}

ensure_ready() {
  if [ ! -x "$TK" ]; then
    warn "First run — a one-time installation is required"
    setup || exit 1
    return 0
  fi
  # Auto-update: if Requirements.txt changed since the last install, refresh.
  if reqs_stale; then
    info_ "Requirements.txt changed — updating dependencies…"
    if install_deps; then
      ok "Dependencies updated"
    else
      warn "Auto-update failed — continuing with the existing environment"
    fi
  fi
}

run_tk() { ensure_ready || exit 1; "$TK" "$@"; }

# ── Test suite ─────────────────────────────────────────────────────────────
run_tests() {
  ensure_ready || exit 1
  spin "Preparing test runner" "$PIP" install -q --disable-pip-version-check pytest pytest-asyncio >/dev/null 2>&1 || true
  rule
  info_ "Running the test suite…"
  "$PY" -m pytest --tb=short
  blank
}

# ── Cleanup ────────────────────────────────────────────────────────────────
clean_all() {
  local freed=""
  if [ -d "$VENV" ]; then
    freed="$(du -sh "$VENV" 2>/dev/null | awk '{print $1}')"
    rm -rf "$VENV"
    ok "Virtual environment removed (${freed:-?} freed)"
  else
    warn "No virtual environment to remove"
  fi
  find "$HERE" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
  rm -rf "$HERE/.pytest_cache" "$HERE/.mypy_cache" "$HERE/.ruff_cache"
  ok "Caches and temporary files removed"
}

# ── Path helpers ───────────────────────────────────────────────────────────
ask_path() {
  local p
  printf '%sTarget path%s (file or folder) [.]: ' "$B" "$R" >&2
  IFS= read -r p || p=""
  p="${p/#\~/$HOME}"
  [ -z "$p" ] && p="."
  if [ ! -e "$p" ]; then err "Path does not exist: $p"; return 1; fi
  printf '%s' "$p" >&"$RESULT_FD"
}

ask_mode() {   # echoes flags
  printf '%sMode%s  [1] dry-run (safe, no writes)   [2] real + .bak   [3] real, no backup   (1): ' \
         "$B" "$R" >&2
  local m; IFS= read -r m || m="1"
  case "${m:-1}" in
    2) printf '%s' "-b" >&"$RESULT_FD" ;;
    3) printf '%s' "" >&"$RESULT_FD" ;;
    *) printf '%s' "-n" >&"$RESULT_FD" ;;
  esac
}

# ── FEATURE: automatic run of every tool, no backup ────────────────────────
run_auto() {
  local path
  path="$(ask_path 3>&1 1>&2)" || return 1
  [ -e "$path" ] || return 1
  blank
  rule
  row_plain "STEP 1 / 2 — Pre-scan (dry run, nothing is written)"
  rule
  run_tk all "$path" -n || { err "Pre-scan failed"; return 1; }
  blank
  warn "The next step rewrites files in place — NO .bak copies will be made."
  if ! ask "Run all tools for real now?" n; then
    info_ "Cancelled — nothing was changed."
    return 0
  fi
  blank
  rule
  row_plain "STEP 2 / 2 — Applying: zwnj → emoji → blank-lines → comments"
  rule
  local start rc=0
  start=$(date +%s)
  run_tk all "$path" -v || rc=$?
  blank
  if [ "$rc" -eq 0 ]; then
    ok "Done in $(( $(date +%s) - start ))s — no backup files created"
  else
    err "Failed (exit $rc) after $(( $(date +%s) - start ))s — some files may be unchanged"
  fi
  return "$rc"
}

row_plain() { printf '%s%s%s\n' "$B" "$1" "$R"; }

# Non-interactive variant used by:  ./Run.sh auto [path]
run_auto_with() {
  local path="$1"
  path="${path/#\~/$HOME}"
  if [ ! -e "$path" ]; then err "Path does not exist: $path"; return 1; fi
  blank
  row_plain "STEP 1 / 2 — Pre-scan (dry run, nothing is written)"
  rule
  run_tk all "$path" -n || { err "Pre-scan failed"; return 1; }
  blank
  warn "Applying for real — NO .bak copies will be created."
  row_plain "STEP 2 / 2 — Applying: zwnj → emoji → blank-lines → comments"
  rule
  local start rc=0
  start=$(date +%s)
  run_tk all "$path" -v || rc=$?
  blank
  if [ "$rc" -eq 0 ]; then
    ok "Done in $(( $(date +%s) - start ))s — no backup files created"
  else
    err "Failed (exit $rc) after $(( $(date +%s) - start ))s — some files may be unchanged"
  fi
  return "$rc"
}

# ── Individual tools ───────────────────────────────────────────────────────
run_one() {
  local tool="$1" path mode
  path="$(ask_path 3>&1 1>&2)" || return 1
  mode="$(ask_mode 3>&1 1>&2)"
  # shellcheck disable=SC2086
  run_tk "$tool" "$path" $mode -v
}

run_all_guided() {
  local path mode
  path="$(ask_path 3>&1 1>&2)" || return 1
  mode="$(ask_mode 3>&1 1>&2)"
  # shellcheck disable=SC2086
  run_tk all "$path" $mode -v
}

run_tui() {
  local path
  path="$(ask_path 3>&1 1>&2)" || return 1
  if [ ! -t 0 ] || [ ! -t 1 ]; then
    err "The TUI needs a real terminal (it does not work inside IDEs or Jupyter)."
    return 1
  fi
  run_tk tui "$path"
}

# ── Menu ───────────────────────────────────────────────────────────────────
# Pad a menu label to N visible columns (locale-independent: never counts bytes).
# NOTE: the banner uses its own pad/row helpers above; this one must keep a
# distinct name, otherwise the later definition silently breaks the banner.
pad_menu() {
  local text="${1-}" width="${2-}" len
  len=${#text}
  printf '%s' "$text"
  while [ "$len" -lt "$width" ]; do
    printf ' '
    len=$((len + 1))
  done
}

menu_item() {
  printf '  %s%-3s%s %s %s%s%s\n' \
    "$B" "${1-}" "$R" "$(pad_menu "${2-}" 33)" "$D" "${3-}" "$R"
}

menu() {
  ensure_python || return 1
  while true; do
    clear 2>/dev/null || true
    banner
    menu_item "[1]"  "Setup / repair environment"        "install or fix .venv"
    menu_item "[2]"  "Capabilities & coverage"           "stats and tool list"
    row_plain "  ── Automation ──────────────────────────────────────────────"
    menu_item "[3]"  "RUN ALL TOOLS - no backup"         "automatic, in place"
    menu_item "[4]"  "RUN ALL TOOLS + .bak backup"         "asks dry-run first"
    row_plain "  ── Single tools ────────────────────────────────────────────"
    menu_item "[5]"  "Invisible chars (keeps ZWNJ)"      "invisible junk cleanup"
    menu_item "[6]"  "Emoji spacing"                     "remove stray spaces"
    menu_item "[7]"  "Extra blank lines"                 "keeps code fences"
    menu_item "[8]"  "Source comments"                   "22 language families"
    row_plain "  ── Workspace ───────────────────────────────────────────────"
    menu_item "[9]"  "Full-screen interface (TUI)"       "browse, preview, run"
    menu_item "[t]"  "Test suite"                       "pytest"
    menu_item "[c]"  "Clean / uninstall"                 "remove .venv"
    menu_item "[0]"  "Exit"
    rule
    printf '%sSelect an option%s › ' "$B" "$R"
    local ch; IFS= read -r ch || exit 0
    blank
    case "$ch" in
      1) setup ;;
      2) run_tk info ;;
      3) run_auto ;;
      4) run_all_guided ;;
      5) run_one zwnj ;;
      6) run_one emoji ;;
      7) run_one blank-lines ;;
      8) run_one comments ;;
      9) run_tui ;;
      t|T|test) run_tests ;;
      c|C|clean) clean_all ;;
      0|q|Q|quit|exit) say "Goodbye — nothing else to clean up."; exit 0 ;;
      *) warn "Unknown option: ${ch}" ;;
    esac
    need_enter
  done
}

# ── Help ───────────────────────────────────────────────────────────────────
help_text() {
  cat <<'HELPTEXT'
TextKit 13.1 — Universal Launcher

  ./Run.sh                  Interactive menu (everything from here)
  ./Run.sh setup            Create / repair the virtual environment
  ./Run.sh auto  [path]     Run ALL tools automatically, NO backup files
  ./Run.sh all   [path]     Run ALL tools (asks dry-run / backup)
  ./Run.sh info             Capabilities and coverage
  ./Run.sh tui   [path]     Full-screen interface (Textual)
  ./Run.sh zwnj|emoji|blank-lines|comments [path] [-n|-b]
  ./Run.sh test             Run the test suite
  ./Run.sh clean            Remove the virtual environment

Flags:  -n dry-run (no writes)   -b keep .bak copies   -v verbose
HELPTEXT
}

# ── Entry point ────────────────────────────────────────────────────────────
cmd="${1:-}"
case "$cmd" in
  ""|menu|-m|--menu)   menu ;;
  setup|install)       banner; setup ;;
  auto|nobackup)       banner; ensure_ready || exit 1; shift; run_auto_with "${1:-.}" ;;
  test|tests|pytest)   banner; run_tests ;;
  clean|uninstall)     clean_all ;;
  tui)                 banner; ensure_ready || exit 1; shift; run_tk tui "${@:-.}" ;;
  info|config|all|zwnj|emoji|blank-lines|comments)
                       banner; ensure_ready || exit 1; exec "$TK" "$@" ;;
  -h|--help|help)      help_text ;;
  *)                   banner; ensure_ready || exit 1; exec "$TK" "$@" ;;
esac

#!/usr/bin/env python3
"""Run.py — TextKit launcher for Windows (and any system without bash).

Usage:
    python Run.py              interactive menu (everything from here)
    python Run.py setup        create / repair the virtual environment
    python Run.py auto [path]  run ALL tools automatically, NO backup files
    python Run.py all  [path]  run ALL tools (asks dry-run / backup)
    python Run.py info         capabilities and coverage
    python Run.py tui  [path]  full-screen interface (Textual)
    python Run.py clean        remove the virtual environment
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV = HERE / ".venv"
REQUIREMENTS = HERE / "Requirements.txt"
STAMP = VENV / ".requirements.stamp"
MIN = (3, 11)

RULE = "─" * 66
BOLD, DIM, RESET = "\033[1m", "\033[2m", "\033[0m"
GREEN, RED, CYAN, YELLOW = "\033[32m", "\033[31m", "\033[36m", "\033[33m"

def _color(text: str, code: str) -> str:
    if "NO_COLOR" in os.environ or not sys.stdout.isatty():
        return text
    return f"{code}{text}{RESET}"

def ok(msg: str) -> None:
    print(_color("✔ ", GREEN) + msg)

def warn(msg: str) -> None:
    print(_color("▲ ", YELLOW) + msg)

def err(msg: str) -> None:
    print(_color("✗ " + msg, RED))

def _bin(name: str) -> Path:
    folder = VENV / ("Scripts" if os.name == "nt" else "bin")
    return folder / (name + (".exe" if os.name == "nt" else ""))

def run(cmd: list[str]) -> int:
    try:
        return subprocess.call(cmd)
    except OSError:
        return 1

def python_ok() -> bool:
    return sys.version_info >= MIN

def banner() -> None:
    installed = _bin("python").exists() and STAMP.exists()
    state = "ready" if installed else "not installed"
    print()
    print(_color("╭" + "─" * 64 + "╮", CYAN))
    print(
        _color("│", CYAN)
        + _color("       T E X T K I T   1 . 0 . 0".center(64), BOLD)
        + _color("│", CYAN)
    )
    print(
        _color("│", CYAN)
        + "  text & code cleanup suite · 2027 edition".center(64)
        + _color("│", CYAN)
    )
    print(_color("├" + "─" * 64 + "┤", CYAN))
    print(_color("│", CYAN) + f" Workspace : {str(HERE)[:50]}".ljust(64) + _color("│", CYAN))
    print(
        _color("│", CYAN) + f" Python    : {sys.version.split()[0]}".ljust(64) + _color("│", CYAN)
    )
    print(_color("│", CYAN) + f" Environment: {state}".ljust(64) + _color("│", CYAN))
    print(_color("╰" + "─" * 64 + "╯", CYAN))

def menu_text() -> str:
    return f"""
  {_color("[1]", CYAN)} Setup / repair environment      install or fix .venv
  {_color("[2]", CYAN)} Capabilities & coverage         stats and tool list
  {_color("── Automation " + "─" * 52, DIM)}
  {_color("[3]", CYAN)} RUN ALL TOOLS — no backup       automatic, in place
  {_color("[4]", CYAN)} RUN ALL TOOLS — asks mode        dry-run / .bak / no backup
  {_color("── Single tools " + "─" * 50, DIM)}
  {_color("[5]", CYAN)} Invisible chars (keeps ZWNJ)    invisible junk cleanup
  {_color("[6]", CYAN)} Emoji spacing                   remove stray spaces
  {_color("[7]", CYAN)} Extra blank lines               keeps code fences
  {_color("[8]", CYAN)} Source comments                 all known formats
  {_color("── Workspace " + "─" * 53, DIM)}
  {_color("[9]", CYAN)} Full-screen interface (TUI)     browse, preview, run
  {_color("[c]", CYAN)} Clean / uninstall               remove .venv
  {_color("[0]", CYAN)} Exit
"""

def setup() -> int:
    if not python_ok():
        err(f"Python {MIN[0]}.{MIN[1]}+ is required (current: {sys.version.split()[0]})")
        print("  Download: https://www.python.org/downloads/")
        return 1
    if not _bin("python").exists():
        print("• Creating virtual environment (.venv)…")
        if run([sys.executable, "-m", "venv", str(VENV)]) != 0:
            err("Could not create the virtual environment")
            return 1
    print("• Installing dependencies (Requirements.txt: typer · rich · textual · regex · charset-normalizer)…")
    pip = str(_bin("pip"))
    if run([pip, "install", "-q", "--upgrade", "pip"]) != 0:
        warn("pip upgrade failed — continuing with the existing pip")
    if run([pip, "install", "-q", "-r", str(REQUIREMENTS)]) != 0:
        err("Dependency installation failed")
        return 1
    shutil.copyfile(REQUIREMENTS, STAMP)
    ok("Ready — launch with: python Run.py")
    return 0

def ensure() -> bool:
    if _bin("python").exists() and STAMP.exists():
        try:
            stale = STAMP.read_bytes() != REQUIREMENTS.read_bytes()
        except OSError:
            stale = True
        if stale:
            print("• Requirements.txt changed — updating dependencies…")
            if setup() != 0:
                warn("Auto-update failed — continuing with the existing environment")
        return True
    warn("First run — a one-time installation is required")
    return setup() == 0

def textkit(*args: str) -> int:
    if not ensure():
        return 1
    env = dict(os.environ)
    env["PYTHONPATH"] = str(HERE) + os.pathsep + env.get("PYTHONPATH", "")
    try:
        return subprocess.call(
            [str(_bin("python")), "-m", "Text_Kit.Cli", *args], cwd=HERE, env=env
        )
    except OSError:
        return 1

TOOLS = {
    "[5]": "zwnj",
    "[6]": "emoji",
    "[7]": "blank-lines",
    "[8]": "comments",
}

def ask_path() -> str:
    raw = input("  Path to a file or folder [default: current folder]: ").strip() or "."
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        raw = raw[1:-1]
    return str(Path(raw).expanduser())

def ask_mode() -> str:
    choice = (
        input("  Mode: 1) dry run   2) apply + .bak backup   3) apply, no backup [1]: ").strip()
        or "1"
    )
    if choice not in {"1", "2", "3"}:
        warn(f"Invalid mode {choice!r} — using dry run")
    return {"2": "-b", "3": ""}.get(choice, "-n")

def run_auto(path: str) -> int:
    """Run all tools in place, without creating any .bak file."""
    if not Path(path).exists():
        err(f"Path does not exist: {path}")
        return 1
    print()
    print(_color("STEP 1 / 2 — Pre-scan (dry run, nothing is written)", BOLD))
    print(_color(RULE, DIM))
    if textkit("all", path, "-n") != 0:
        err("Pre-scan failed — nothing was changed")
        return 1
    print()
    warn("Applying for real — NO .bak copies will be created.")
    print(_color("STEP 2 / 2 — Applying: zwnj → emoji → blank-lines → comments", BOLD))
    print(_color(RULE, DIM))
    rc = textkit("all", path, "-v")
    print()
    if rc == 0:
        ok("Done — no backup files created")
    else:
        err("Finished with errors — see the log above")
    return rc

def run_all(path: str, extra_args: list[str] | None = None) -> int:
    if not Path(path).exists():
        err(f"Path does not exist: {path}")
        return 1
    if extra_args:
        return textkit("all", path, *extra_args)
    if not sys.stdin.isatty():
        return textkit("all", path, "-n")
    extra = ask_mode()
    return textkit("all", path, *([extra] if extra else []))

def clean() -> int:
    if not VENV.exists():
        warn("No virtual environment to remove")
        return 0
    shutil.rmtree(VENV, ignore_errors=True)
    if VENV.exists():
        err("Could not remove the virtual environment completely")
        return 1
    ok("Virtual environment removed")
    return 0

def menu() -> int:
    while True:
        banner()
        print(menu_text())
        print(_color(RULE, DIM))
        choice = input("  Select an option › ").strip().lower()
        if choice in {"0", "q", "exit"}:
            print("Goodbye — nothing else to clean up.")
            return 0
        if choice in {"1", "setup"}:
            setup()
        elif choice in {"2", "info"}:
            textkit("info")
        elif choice in {"3", "auto"}:
            run_auto(ask_path())
        elif choice in {"4", "all"}:
            run_all(ask_path())
        elif choice in TOOLS or choice in {"5", "6", "7", "8"}:
            key = choice if choice.startswith("[") else f"[{choice}]"
            path = ask_path()
            if not Path(path).exists():
                err(f"Path does not exist: {path}")
                continue
            extra = ask_mode()
            textkit(TOOLS[key], path, *([extra] if extra else []))
        elif choice in {"9", "tui"}:
            textkit("tui", ask_path())
        elif choice in {"c", "clean", "uninstall"}:
            clean()
        else:
            err(f"Invalid option: {choice}")

def main() -> int:
    args = sys.argv[1:]
    if not args:
        return menu()
    head, rest = args[0], args[1:]
    if head in {"setup", "install"}:
        if rest:
            err("setup takes no arguments")
            return 2
        return setup()
    if head in {"auto", "nobackup", "all"} and rest and rest[0] in {"-h", "--help", "help"}:
        print(__doc__)
        return 0
    if head in {"auto", "nobackup"}:
        if len(rest) > 1:
            err("auto takes at most one path")
            return 2
        return run_auto(rest[0] if rest else ".")
    if head == "all":
        return run_all(rest[0] if rest else ".", rest[1:])
    if head in {"clean", "uninstall"}:
        if rest:
            err("clean takes no arguments")
            return 2
        return clean()
    if head in {"-h", "--help", "help"}:
        print(__doc__)
        return 0
    if head == "tui":
        return textkit("tui", *(rest or ["."]))
    return textkit(*args)

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print()
        raise SystemExit(130) from None

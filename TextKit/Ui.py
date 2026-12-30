"""لایه نمایش مشترک (Rich) برای CLI."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table
from rich.text import Text

from .Core.Result import FileResult, Outcome, Stats

OUTCOME_STYLE = {
    Outcome.CHANGED: ("✓", "bold green"),
    Outcome.UNCHANGED: ("·", "dim"),
    Outcome.SKIPPED: ("→", "yellow"),
    Outcome.FAILED: ("✗", "bold red"),
}

def make_console(*, quiet: bool = False, force_terminal: bool | None = None) -> Console:
    return Console(quiet=quiet, force_terminal=force_terminal, highlight=False, soft_wrap=False)

def banner(console: Console, version: str) -> None:
    text = Text()
    text.append("  TextKit ", style="bold white on #6d28d9")
    text.append(f" v{version}  ", style="dim")
    text.append("پاک‌سازی متن و کد — نسل ۲۰۲۷", style="italic #a78bfa")
    console.print(Panel(text, border_style="#6d28d9", padding=(0, 1)))

def progress_bar(console: Console, total: int) -> Progress:
    return Progress(
        SpinnerColumn(style="#a78bfa"),
        TextColumn("[bold]{task.description}"),
        BarColumn(bar_width=None, complete_style="#6d28d9", finished_style="green"),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    )

def result_line(result: FileResult, *, root: str = "") -> Text:
    icon, style = OUTCOME_STYLE[result.outcome]
    path = str(result.path)
    if root:
        try:
            from pathlib import Path

            path = str(result.path.relative_to(Path(root).resolve()))
        except ValueError:
            pass
    line = Text()
    line.append(f"{icon} ", style=style)
    line.append(path, style="white" if result.outcome is Outcome.CHANGED else "dim")
    if result.message:
        line.append(
            f"  {result.message}", style=style if result.outcome is Outcome.FAILED else "dim"
        )
    if result.detail and result.outcome is Outcome.FAILED:
        line.append(f"  ({result.detail})", style="red")
    return line

def summary_panel(console: Console, stats: Stats, *, dry_run: bool) -> None:
    table = Table.grid(padding=(0, 2))
    table.add_column(justify="right", style="dim")
    table.add_column(justify="left", style="bold")
    table.add_row("فایل‌های بررسی‌شده", str(stats.total))
    table.add_row("تغییر یافته", f"[green]{stats.changed}[/]")
    table.add_row("بدون تغییر", f"[dim]{stats.unchanged}[/]")
    table.add_row("رد شده", f"[yellow]{stats.skipped}[/]")
    table.add_row("خطا", f"[red]{stats.failed}[/]" if stats.failed else "0")
    table.add_row("مجموع تغییرات", str(stats.total_changes))
    table.add_row("زمان", f"{stats.duration_ms / 1000:.2f}s")

    title = "حالت آزمایشی (dry-run)" if dry_run else "خلاصه اجرا"
    console.print(Panel(table, title=title, border_style="green" if stats.failed == 0 else "red"))

def failure_table(console: Console, stats: Stats) -> None:
    if not stats.failed:
        return
    table = Table(title="خطاها", border_style="red", show_lines=False)
    table.add_column("فایل", overflow="fold")
    table.add_column("علت", style="red", overflow="fold")
    for result in stats.failures:
        table.add_row(str(result.path), result.detail or result.message)
    console.print(table)

__all__ = [
    "banner",
    "failure_table",
    "make_console",
    "progress_bar",
    "result_line",
    "summary_panel",
]

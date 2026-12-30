"""رابط خط فرمان TextKit با Typer + Rich."""

from __future__ import annotations

import codecs
import json
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer
from rich.markup import escape as markup_escape

from . import __version__
from .Core import Config, Tool, create, create_chain, load_config, run_tool, tool_names
from .Core.Kinds import supported_extensions
from .Core.Result import Stats
from .Errors import TextKitError
from .Tools.Blank_Lines import BlankLineMode, BlankLineTool
from .Tools.Comments import CommentMode, CommentTool, supported_languages
from .Tools.Zwnj import ZwnjMode, ZwnjTool
from .Ui import banner, failure_table, make_console, progress_bar, result_line, summary_panel

app = typer.Typer(
    name="textkit",
    help="TextKit 1.0.0 — پاک‌سازی متن و کد با رابط مدرن (نسل ۲۰۲۷).",
    add_completion=True,
    no_args_is_help=True,
    rich_markup_mode="rich",
)

ROOT_HELP = "مسیر فایل یا پوشه (پیش‌فرض: پوشه جاری)."

def _version(value: bool) -> None:
    if value:
        typer.echo(f"textkit {__version__}")
        raise typer.Exit()

def _build_config(
    roots: list[Path],
    *,
    dry_run: bool | None,
    backup: bool | None,
    verbose: bool | None,
    workers: int | None,
    config_file: Path | None,
    encoding: list[str] | None,
) -> Config:
    roots[:] = [root.expanduser() for root in roots]
    for root in roots:
        if not root.exists():
            typer.secho(f"مسیر وجود ندارد: {root}", err=True, fg=typer.colors.RED)
            raise typer.Exit(2)
    try:
        base = load_config(config_file, search_from=roots[0] if roots else None)
    except TextKitError as exc:
        typer.secho(exc.formatted, err=True, fg=typer.colors.RED)
        raise typer.Exit(exc.exit_code) from exc
    overrides: dict[str, object] = {
        "dry_run": dry_run,
        "backup": backup,
        "verbose": verbose,
        "workers": workers,
    }
    if encoding:
        for name in encoding:
            try:
                decoded = codecs.getincrementaldecoder(name)(errors="strict").decode(b"a")
            except (LookupError, UnicodeDecodeError):
                typer.secho(f"کدگذاری ناشناخته: {name}", err=True, fg=typer.colors.RED)
                raise typer.Exit(2) from None
            if not isinstance(decoded, str):
                typer.secho(f"کدگذاری غیرمتنی مجاز نیست: {name}", err=True, fg=typer.colors.RED)
                raise typer.Exit(2)
        overrides["encodings"] = tuple(encoding)
    return base.merged(**overrides)

def _execute(tool: Tool, roots: list[Path], *, as_json: bool, quiet: bool) -> NoReturn:
    """اجرای ابزار با نمایش پیشرفت/خلاصه یا خروجی JSON."""
    import time

    from .Core.Tool import discover_files, process_file

    console = make_console(quiet=quiet or as_json)
    if not as_json and not quiet:
        banner(console, __version__)

    started = time.perf_counter()
    stats = Stats()

    if as_json:
        stats = run_tool(tool, roots)
        stats.duration_ms = (time.perf_counter() - started) * 1000
    else:
        try:
            files = discover_files(roots, tool.config, tool)
        except OSError as exc:
            console.print(f"[red]خطا در پیمایش مسیر:[/] {markup_escape(str(exc))}")
            raise typer.Exit(1) from exc
        if not files:
            console.print("[yellow]فایلی برای پردازش یافت نشد.[/]")
            raise typer.Exit(0)

        console.print(
            f"[dim]ریشه:[/] {' · '.join(markup_escape(str(r)) for r in roots)}  "
            f"[dim]·[/]  {len(files)} فایل  [dim]·[/]  {tool.title}"
        )
        workers = min(tool.config.max_workers, max(1, len(files)))
        with progress_bar(console) as progress:
            task = progress.add_task(tool.title, total=len(files))
            if workers == 1:
                results = (process_file(path, tool) for path in files)
                for result in results:
                    stats.add(result)
                    if tool.config.verbose or result.outcome.value in {"changed", "failed"}:
                        progress.console.print(result_line(result, root=str(roots[0])))
                    progress.advance(task)
            else:
                from concurrent.futures import ThreadPoolExecutor, as_completed

                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = [pool.submit(process_file, path, tool) for path in files]
                    for future in as_completed(futures):
                        result = future.result()
                        stats.add(result)
                        if tool.config.verbose or result.outcome.value in {"changed", "failed"}:
                            progress.console.print(result_line(result, root=str(roots[0])))
                        progress.advance(task)
                stats.results.sort(key=lambda r: str(r.path))
        stats.duration_ms = (time.perf_counter() - started) * 1000

    if as_json:
        typer.echo(json.dumps(stats.to_dict(), ensure_ascii=False, indent=2))
    else:
        summary_panel(console, stats, dry_run=tool.config.dry_run)
        failure_table(console, stats)

    raise typer.Exit(1 if stats.failed else 0)

@app.callback()
def main_callback(
    version: Annotated[
        bool,
        typer.Option("--version", "-V", help="نمایش نسخه", callback=_version, is_eager=True),
    ] = False,
) -> None:
    """TextKit — ابزارهای پاک‌سازی متن و کد."""

@app.command("zwnj")
def zwnj_cmd(
    roots: Annotated[list[Path] | None, typer.Argument(help=ROOT_HELP)] = None,
    mode: Annotated[
        ZwnjMode,
        typer.Option(
            "--mode",
            "-m",
            help="preserve (پیش‌فرض): فقط نویسه‌های نامرئی · space/remove/narrow: تبدیل نیم‌فاصله",
        ),
    ] = ZwnjMode.PRESERVE,
    dry_run: Annotated[bool | None, typer.Option("--dry-run/--no-dry-run", "-n")] = None,
    backup: Annotated[bool | None, typer.Option("--backup/--no-backup", "-b", help="ساخت نسخه پشتیبان .bak")] = None,
    verbose: Annotated[bool | None, typer.Option("--verbose/--no-verbose", "-v")] = None,
    workers: Annotated[int | None, typer.Option("--workers", "-w", help="0 = خودکار", ge=0, le=256)] = None,
    encoding: Annotated[list[str] | None, typer.Option("--encoding", "-e")] = None,
    config_file: Annotated[Path | None, typer.Option("--config", "-c")] = None,
    json_out: Annotated[bool, typer.Option("--json", help="خروجی JSON ماشین‌خوان")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q")] = False,
) -> None:
    """پاک‌سازی نویسه‌های نامرئی؛ نیم‌فاصلهٔ فارسی حفظ می‌شود (تبدیل نیم‌فاصله: --mode space)."""
    targets = roots or [Path.cwd()]
    config = _build_config(
        targets,
        dry_run=dry_run,
        backup=backup,
        verbose=verbose,
        workers=workers,
        config_file=config_file,
        encoding=encoding,
    )
    _execute(ZwnjTool(config, mode=mode), targets, as_json=json_out, quiet=quiet)

@app.command("emoji")
def emoji_cmd(
    roots: Annotated[list[Path] | None, typer.Argument(help=ROOT_HELP)] = None,
    dry_run: Annotated[bool | None, typer.Option("--dry-run/--no-dry-run", "-n")] = None,
    backup: Annotated[bool | None, typer.Option("--backup/--no-backup", "-b")] = None,
    verbose: Annotated[bool | None, typer.Option("--verbose/--no-verbose", "-v")] = None,
    workers: Annotated[int | None, typer.Option("--workers", "-w", ge=0, le=256)] = None,
    encoding: Annotated[list[str] | None, typer.Option("--encoding", "-e")] = None,
    config_file: Annotated[Path | None, typer.Option("--config", "-c")] = None,
    json_out: Annotated[bool, typer.Option("--json")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q")] = False,
) -> None:
    """اصلاح فاصله‌های اضافی اطراف ایموجی."""
    targets = roots or [Path.cwd()]
    config = _build_config(
        targets,
        dry_run=dry_run,
        backup=backup,
        verbose=verbose,
        workers=workers,
        config_file=config_file,
        encoding=encoding,
    )
    from .Tools.Emoji import EmojiSpacingTool

    _execute(EmojiSpacingTool(config), targets, as_json=json_out, quiet=quiet)

@app.command("blank-lines")
def blank_lines_cmd(
    roots: Annotated[list[Path] | None, typer.Argument(help=ROOT_HELP)] = None,
    mode: Annotated[BlankLineMode, typer.Option("--mode", "-m")] = BlankLineMode.COLLAPSE,
    max_blank: Annotated[int, typer.Option("--max-blank", help="حداکثر خط خالی مجاز", ge=0)] = 1,
    dry_run: Annotated[bool | None, typer.Option("--dry-run/--no-dry-run", "-n")] = None,
    backup: Annotated[bool | None, typer.Option("--backup/--no-backup", "-b")] = None,
    verbose: Annotated[bool | None, typer.Option("--verbose/--no-verbose", "-v")] = None,
    workers: Annotated[int | None, typer.Option("--workers", "-w", ge=0, le=256)] = None,
    encoding: Annotated[list[str] | None, typer.Option("--encoding", "-e")] = None,
    config_file: Annotated[Path | None, typer.Option("--config", "-c")] = None,
    json_out: Annotated[bool, typer.Option("--json")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q")] = False,
) -> None:
    """حذف خطوط خالی تکراری (با حفظ بلوک‌های کد)."""
    targets = roots or [Path.cwd()]
    config = _build_config(
        targets,
        dry_run=dry_run,
        backup=backup,
        verbose=verbose,
        workers=workers,
        config_file=config_file,
        encoding=encoding,
    )
    tool = BlankLineTool(config, mode=mode, max_blank=max_blank)
    _execute(tool, targets, as_json=json_out, quiet=quiet)

@app.command("comments")
def comments_cmd(
    roots: Annotated[list[Path] | None, typer.Argument(help=ROOT_HELP)] = None,
    mode: Annotated[CommentMode, typer.Option("--mode", "-m")] = CommentMode.ALL,
    keep_docstrings: Annotated[bool, typer.Option("--keep-docstrings/--drop-docstrings")] = True,
    dry_run: Annotated[bool | None, typer.Option("--dry-run/--no-dry-run", "-n")] = None,
    backup: Annotated[bool | None, typer.Option("--backup/--no-backup", "-b")] = None,
    verbose: Annotated[bool | None, typer.Option("--verbose/--no-verbose", "-v")] = None,
    workers: Annotated[int | None, typer.Option("--workers", "-w", ge=0, le=256)] = None,
    encoding: Annotated[list[str] | None, typer.Option("--encoding", "-e")] = None,
    config_file: Annotated[Path | None, typer.Option("--config", "-c")] = None,
    json_out: Annotated[bool, typer.Option("--json")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q")] = False,
) -> None:
    """حذف کامنت‌های کد (همه فرمت‌های شناخته‌شده، امن نسبت به رشته‌ها)."""
    targets = roots or [Path.cwd()]
    config = _build_config(
        targets,
        dry_run=dry_run,
        backup=backup,
        verbose=verbose,
        workers=workers,
        config_file=config_file,
        encoding=encoding,
    )
    tool = CommentTool(config, mode=mode, keep_docstrings=keep_docstrings)
    _execute(tool, targets, as_json=json_out, quiet=quiet)

@app.command("all")
def all_cmd(
    roots: Annotated[list[Path] | None, typer.Argument(help=ROOT_HELP)] = None,
    dry_run: Annotated[bool | None, typer.Option("--dry-run/--no-dry-run", "-n")] = None,
    backup: Annotated[bool | None, typer.Option("--backup/--no-backup", "-b")] = None,
    verbose: Annotated[bool | None, typer.Option("--verbose/--no-verbose", "-v")] = None,
    workers: Annotated[int | None, typer.Option("--workers", "-w", ge=0, le=256)] = None,
    encoding: Annotated[list[str] | None, typer.Option("--encoding", "-e")] = None,
    config_file: Annotated[Path | None, typer.Option("--config", "-c")] = None,
    json_out: Annotated[bool, typer.Option("--json")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q")] = False,
) -> None:
    """اجرای زنجیره‌ای همه ابزارها در یک پاس (zwnj ← emoji ← blank-lines ← comments)."""
    targets = roots or [Path.cwd()]
    config = _build_config(
        targets,
        dry_run=dry_run,
        backup=backup,
        verbose=verbose,
        workers=workers,
        config_file=config_file,
        encoding=encoding,
    )
    _execute(create_chain(config), targets, as_json=json_out, quiet=quiet)

@app.command("tui")
def tui_cmd(
    root: Annotated[Path | None, typer.Argument(help="پوشه‌ای که در TUI باز شود")] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", "-n", help="در حالت آزمایشی شروع کن")
    ] = False,
) -> None:
    """بازکردن رابط تمام‌صفحه (Textual)."""
    try:
        from .Tui.App import TextKitApp
    except ImportError as exc:  # pragma: no cover
        typer.echo(f"Textual نصب نیست: {exc}", err=True)
        raise typer.Exit(4) from exc

    target = (root or Path.cwd()).expanduser()
    if not target.exists():
        typer.secho(f"مسیر وجود ندارد: {target}", err=True, fg=typer.colors.RED)
        raise typer.Exit(2)
    TextKitApp(root=target, dry_run=dry_run).run()

@app.command("info")
def info_cmd(
    json_out: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """نمایش قابلیت‌ها، زبان‌ها و پسوندهای پشتیبانی‌شده."""
    from .Tools.Comments import coverage_report

    coverage: dict[str, Any] = coverage_report()
    payload: dict[str, Any] = {
        "version": __version__,
        "tools": [create(name, Config()).describe() for name in tool_names()],
        "comment_languages": supported_languages(),
        "text_extensions": sorted(supported_extensions()),
        "coverage": coverage,
    }
    if json_out:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    console = make_console()
    banner(console, __version__)
    from rich.table import Table

    table = Table(title="ابزارها", border_style="#6d28d9", show_lines=False)
    table.add_column("کلید", style="bold #a78bfa")
    table.add_column("عنوان")
    table.add_column("توضیح", style="dim")
    for tool in payload["tools"]:
        table.add_row(str(tool["name"]), str(tool["title"]), str(tool["description"]))
    console.print(table)
    console.print(
        f"[dim]خانواده‌های زبان کامنت‌دار:[/] {len(payload['comment_languages'])} · "
        f"[dim]پسوند زبان‌شناسایی‌شده:[/] {coverage['extension_count']} · "
        f"[dim]پسوند متنی:[/] {len(payload['text_extensions'])} · "
        f"[dim]نام‌های ویژه:[/] {len(coverage['special_names'])}"
    )
    console.print(
        f"[dim]فرمت‌های بدون کامنت (ابزار کامنت دستشان نمی‌زند، بقیه ابزارها کار می‌کنند):[/] "
        f"{len(coverage['no_comment'])} · "
        f"[dim]فرمت دودویی شناخته‌شده (هرگز پردازش نمی‌شود):[/] "
        f"{len(coverage['binary_extensions'])}"
    )

@app.command("config")
def config_cmd(
    path: Annotated[Path | None, typer.Option("--config", "-c")] = None,
) -> None:
    """نمایش پیکربندی مؤثر."""
    try:
        config = load_config(path)
    except TextKitError as exc:
        typer.secho(exc.formatted, err=True, fg=typer.colors.RED)
        raise typer.Exit(exc.exit_code) from exc
    typer.echo(json.dumps(config.to_dict(), ensure_ascii=False, indent=2))

if __name__ == "__main__":  # pragma: no cover
    app()

"""رابط تمام‌صفحه TextKit (Textual) — نسل ۲۰۲۷.

ویژگی‌ها:
* مرور فایل‌ها + پیش‌نمایش diff قبل/بعد
* انتخاب ابزار و حالت (نیازمند/آزمایشی/پشتیبان)
* اجرای غیرمسدودکننده روی worker تا UI روان بماند
* میان‌برهای صفحه‌کلید و نوار وضعیت زنده
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, ClassVar

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.reactive import reactive
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    Footer,
    Header,
    Label,
    Select,
    Static,
    TabbedContent,
    TabPane,
)

from .. import __version__
from ..Core import (
    Config,
    Tool,
    create,
    create_chain,
    discover_files,
    load_config,
    process_file,
    tool_names,
)
from ..Core.Result import FileResult, Outcome, Stats
from ..Errors import TextKitError
from ..Tools.Comments import spec_for

CSS = """
Screen { background: #0b0b12; color: #e6e6f0; }
Header { background: #16162a; color: #c4b5fd; }
Footer { background: #16162a; color: #8b8ba7; }
#body { height: 1fr; }
#sidebar { width: 34; border-right: solid #26264a; padding: 1; }
#main { width: 1fr; }
.title { color: #c4b5fd; text-style: bold; padding: 0 0 1 0; }
.muted { color: #8b8ba7; }
DataTable { height: 1fr; background: #0b0b12; }
DataTable > .datatable--header { background: #16162a; color: #c4b5fd; }
DataTable > .datatable--cursor { background: #2a2a52; }
#actions { height: auto; padding: 1 0; }
Button { margin: 0 1 0 0; }
Button.-primary { background: #6d28d9; }
Button.-success { background: #15803d; }
#status { height: auto; padding: 1; border-top: solid #26264a; color: #a5a5c0; }
#diff { padding: 1 2; }
"""

class TextKitApp(App[None]):
    """برنامه اصلی."""

    CSS = CSS
    TITLE = "TextKit"
    SUB_TITLE = f"v{__version__}"

    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("r", "scan", "اسکن"),
        Binding("enter", "run", "اجرا"),
        Binding("d", "toggle_dry", "آزمایشی"),
        Binding("ctrl+q", "quit", "خروج"),
    ]

    busy = reactive(False)
    dry_run = reactive(False)

    def __init__(self, root: Path | None = None, *, dry_run: bool = False) -> None:
        super().__init__()
        self.root = (root or Path.cwd()).expanduser().resolve()
        self._config_error = ""
        try:
            self._base_config = load_config(search_from=self.root)
        except TextKitError as exc:
            self._base_config = Config()
            self._config_error = exc.message
        self.dry_run = dry_run or self._base_config.dry_run
        self._results: dict[Path, FileResult] = {}
        self._columns: list[Any] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                yield Label("ابزار", classes="title")
                yield Select(
                    [(name, name) for name in [*tool_names(), "all"]],
                    value=tool_names()[0],
                    allow_blank=False,
                    id="tool-select",
                )
                yield Label("گزینه‌ها", classes="title")
                yield Checkbox("حالت آزمایشی (بدون نوشتن)", self.dry_run, id="dry")
                yield Checkbox("پشتیبان .bak", self._base_config.backup, id="backup")
                yield Label(f"ریشه:\n{self.root}", classes="muted", id="root-label")
                with Vertical(id="actions"):
                    yield Button("اسکن فایل‌ها  [r]", id="scan", variant="primary")
                    yield Button("اجرا  [Enter]", id="run", variant="success")
            with Vertical(id="main"), TabbedContent(initial="tab-files"):
                with TabPane("فایل‌ها", id="tab-files"):
                    yield DataTable(id="files", cursor_type="row", zebra_stripes=True)
                with TabPane("پیش‌نمایش", id="tab-diff"):
                    yield VerticalScroll(Static(id="diff"))
                with TabPane("گزارش", id="tab-report"):
                    yield VerticalScroll(Static(id="report"))
        yield Static(id="status")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#files", DataTable)
        self._columns = table.add_columns("وضعیت", "فایل", "نوع", "تغییرات", "زمان")
        if self._config_error:
            self._set_status(f"خطای پیکربندی: {self._config_error}")
        else:
            self._set_status("آماده · برای اسکن کلید r را بزنید")
            self.action_scan()

    def _selected_tool(self) -> Tool | None:
        config = self._config()
        if config is None:
            return None
        name = str(self.query_one("#tool-select", Select).value)
        return create_chain(config) if name == "all" else create(name, config)

    def action_scan(self) -> None:
        if self.busy:
            return
        tool = self._selected_tool()
        if tool is not None:
            self._set_busy(True)
            self._scan_worker(tool)

    @work(exclusive=True, thread=True)
    def _scan_worker(self, tool: Tool) -> None:
        try:
            files = discover_files([self.root], tool.config, tool)
        except OSError as exc:
            self.call_from_thread(self._set_status, f"خطا در اسکن: {exc}")
            return
        finally:
            self.call_from_thread(self._set_busy, False)
        self.call_from_thread(self._fill_table, files)
        self.call_from_thread(self._set_status, f"{len(files)} فایل یافت شد · {tool.title}")

    def action_run(self) -> None:
        if self.busy:
            return
        tool = self._selected_tool()
        if tool is not None:
            self._set_busy(True)
            self._run_worker(tool)

    @work(exclusive=True, thread=True)
    def _run_worker(self, tool: Tool) -> None:
        import time

        started = time.perf_counter()
        try:
            files = discover_files([self.root], tool.config, tool)
        except OSError as exc:
            self.call_from_thread(self._set_busy, False)
            self.call_from_thread(self._set_status, f"خطا در اسکن: {exc}")
            return
        self.call_from_thread(self._fill_table, files)
        self.call_from_thread(self._set_status, f"در حال اجرای {tool.title} روی {len(files)} فایل…")

        stats = Stats()
        try:
            for index, path in enumerate(files, start=1):
                result = process_file(path, tool)
                stats.add(result)
                self.call_from_thread(self._update_row, path, result, index, len(files))
        finally:
            stats.duration_ms = (time.perf_counter() - started) * 1000
            self.call_from_thread(self._finish, stats)

    def action_toggle_dry(self) -> None:
        checkbox = self.query_one("#dry", Checkbox)
        checkbox.value = not checkbox.value
        self.dry_run = checkbox.value

    def _config(self) -> Config | None:
        if self._config_error:
            self._set_status(f"خطای پیکربندی: {self._config_error}")
            return None
        return self._base_config.merged(
            dry_run=self.query_one("#dry", Checkbox).value,
            backup=self.query_one("#backup", Checkbox).value,
        )

    def _set_busy(self, value: bool) -> None:
        self.busy = value
        for button_id in ("#scan", "#run"):
            self.query_one(button_id, Button).disabled = value

    def _set_status(self, message: str) -> None:
        self.query_one("#status", Static).update(Text(message, style="#a5a5c0"))

    def _fill_table(self, files: list[Path]) -> None:
        table = self.query_one("#files", DataTable)
        table.clear()
        self._results.clear()
        for path in files:
            spec = spec_for(path)
            kind = spec.name if spec else "متن"
            table.add_row(
                "…",
                str(path.relative_to(self.root)) if self.root in path.parents else str(path),
                kind,
                "-",
                "-",
                key=str(path),
            )
        self._set_status(f"{len(files)} فایل بارگذاری شد")

    def _update_row(self, path: Path, result: FileResult, index: int, total: int) -> None:
        table = self.query_one("#files", DataTable)
        self._results[path] = result
        icon = {
            Outcome.CHANGED: "[green]✓[/]",
            Outcome.UNCHANGED: "[dim]·[/]",
            Outcome.SKIPPED: "[yellow]→[/]",
            Outcome.FAILED: "[red]✗[/]",
        }[result.outcome]
        key = str(path)
        columns = self._columns
        if len(columns) >= 5:
            try:
                table.update_cell(key, columns[0], icon)
                table.update_cell(
                    key, columns[3], str(result.changes) if result.changes else "-"
                )
                table.update_cell(key, columns[4], f"{result.duration_ms:.0f}ms")
            except Exception:
                pass
        self._set_status(f"پردازش {index}/{total} · {path.name}")

    def _finish(self, stats: Stats) -> None:
        self._set_busy(False)
        mode = "آزمایشی" if self.query_one("#dry", Checkbox).value else "نوشتن"
        self._set_status(
            f"پایان ({mode}) · {stats.changed} تغییر · {stats.unchanged} بدون تغییر · {stats.failed} خطا"
            f" · {stats.duration_ms / 1000:.2f}s"
        )
        report = self.query_one("#report", Static)
        report.update(
            Text.from_markup(
                f"[bold #c4b5fd]گزارش اجرا[/]\n\n"
                f"کل فایل‌ها: {stats.total}\n"
                f"[green]تغییر یافته: {stats.changed}[/]\n"
                f"بدون تغییر: {stats.unchanged}\n"
                f"[yellow]رد شده: {stats.skipped}[/]\n"
                f"[red]خطا: {stats.failed}[/]\n"
                f"مجموع تغییرات: {stats.total_changes}\n"
                f"زمان کل: {stats.duration_ms / 1000:.2f}s"
            )
        )

    @on(DataTable.RowHighlighted, "#files")
    def _preview(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key is None or event.row_key.value is None:
            return
        result = self._results.get(Path(event.row_key.value))
        diff = self.query_one("#diff", Static)
        if result is None:
            diff.update(Text("برای دیدن پیش‌نمایش، ابتدا اجرا کنید (Enter).", style="dim"))
            return
        diff.update(self._render_diff(result))

    def _render_diff(self, result: FileResult) -> Text:
        if result.outcome is Outcome.FAILED:
            return Text(f"{result.message}\n{result.detail}", style="red")
        if not result.preview_before and not result.preview_after:
            return Text("پیش‌نمایشی موجود نیست.", style="dim")

        text = Text()
        text.append(f"{result.path}\n", style="bold #c4b5fd")
        text.append(f"{result.changes} تغییر\n\n", style="#a78bfa")
        if result.preview_before == result.preview_after:
            text.append("بدون تغییر\n", style="dim")
            return text
        for line in difflib.unified_diff(
            result.preview_before.splitlines(),
            result.preview_after.splitlines(),
            lineterm="",
            n=3,
        ):
            style = "green" if line.startswith("+") else "red" if line.startswith("-") else "dim"
            text.append(f"{line}\n", style=style)
        return text

    @on(Select.Changed, "#tool-select")
    def _tool_changed(self, event: Select.Changed) -> None:
        if event.value is not None:
            self._set_status(f"ابزار انتخاب‌شده: {event.value} · برای اسکن r را بزنید")

    @on(Button.Pressed, "#scan")
    def _scan_pressed(self) -> None:
        self.action_scan()

    @on(Button.Pressed, "#run")
    def _run_pressed(self) -> None:
        self.action_run()

    async def action_quit(self) -> None:
        self.exit()

__all__ = ["TextKitApp"]

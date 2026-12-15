"""Boss Elimination settings dialog, mirroring the sweep-only options."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any, Callable

from .gui_widgets import (
    ACCENT,
    ACCENT_SOFT,
    BORDER,
    MUTED,
    SUBTLE,
    SURFACE,
    TEXT,
    WARNING,
    CheckBox,
    RadioDot,
    RoundedButton,
    rounded_rect_points,
)
from .task_model import (
    BOSS_BATTLE_RECORDS,
    BOSS_CROSSROAD_STAGE,
    BOSS_DROP_RANGES,
    BOSS_DROP_RANGE_ORDER,
    BOSS_STAGE_NAMES,
    TaskSpec,
)

FONT_FAMILY = "Microsoft YaHei UI"
FONT_BODY = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_SMALL_BOLD = (FONT_FAMILY, 9, "bold")
FONT_TINY = (FONT_FAMILY, 8)
FONT_SECTION = (FONT_FAMILY, 11, "bold")

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets"


class _StageRow(tk.Frame):
    def __init__(
        self,
        parent: tk.Widget,
        dialog: "BossSettingsDialog",
        stage: str,
        number: int,
    ) -> None:
        super().__init__(parent, bg=SURFACE, cursor="hand2")
        self.dialog = dialog
        self.stage = stage
        self.dot = RadioDot(
            self,
            dialog.stage_var,
            stage,
            command=dialog._on_stage_variable_changed,
            background=SURFACE,
            size=18,
        )
        self.dot.pack(side="left", padx=(4, 6), pady=4)
        self.label = tk.Label(
            self,
            text=f"{number:02d}  {stage}",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            cursor="hand2",
        )
        self.label.pack(side="left", fill="x", expand=True)
        for widget in (self, self.label):
            widget.bind("<Button-1>", self._click)
        self.refresh()

    def _click(self, _event=None) -> None:
        self.dialog.stage_var.set(self.stage)
        self.dialog._on_stage_variable_changed()

    def refresh(self) -> None:
        selected = self.dialog.stage_var.get() == self.stage
        background = ACCENT_SOFT if selected else SURFACE
        self.configure(bg=background)
        self.label.configure(
            bg=background, fg=ACCENT if selected else TEXT
        )
        self.dot.set_background(background)


class _DropRangeRow(tk.Frame):
    def __init__(
        self,
        parent: tk.Widget,
        dialog: "BossSettingsDialog",
        drop_id: str,
        *,
        enabled: bool = True,
    ) -> None:
        super().__init__(parent, bg=SURFACE)
        self.dialog = dialog
        self.drop_id = drop_id
        self._enabled = enabled
        self.image: tk.PhotoImage | None = None
        info = BOSS_DROP_RANGES[drop_id]
        icon_path = ASSET_DIR / info["icon"]
        self.icon = tk.Label(self, bg=SURFACE, bd=0)
        if icon_path.is_file():
            try:
                self.image = tk.PhotoImage(file=str(icon_path))
                self.icon.configure(image=self.image)
            except tk.TclError:
                self.icon.configure(text="◆", fg=TEXT, font=FONT_BODY)
        else:
            self.icon.configure(text="◆", fg=TEXT, font=FONT_BODY)
        self.icon.pack(side="left", padx=(2, 5), pady=2)
        self.dot = RadioDot(
            self,
            dialog.drop_var,
            drop_id,
            command=dialog._refresh_summary,
            background=SURFACE,
            size=17,
            enabled=enabled,
        )
        self.dot.pack(side="left", padx=(0, 4))
        self.label = tk.Label(
            self,
            text=info["label"],
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
        )
        self.label.pack(side="left", fill="x", expand=True)
        for widget in (self, self.icon, self.label):
            widget.bind("<Button-1>", self._click)
        self.refresh()

    def _click(self, _event=None) -> None:
        if self._enabled:
            self.dialog.drop_var.set(self.drop_id)
            self.dialog._refresh_summary()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.dot.set_enabled(self._enabled)
        color = TEXT if self._enabled else "#B2BAC8"
        self.label.configure(fg=color)
        self.icon.configure(fg=color)

    def refresh(self) -> None:
        selected = self.drop_var_selected() and self._enabled
        background = ACCENT_SOFT if selected else SURFACE
        self.configure(bg=background)
        self.label.configure(bg=background, fg=ACCENT if selected else (TEXT if self._enabled else "#B2BAC8"))
        self.icon.configure(bg=background)
        self.dot.set_background(background)
        self.dot.set_enabled(self._enabled)

    def drop_var_selected(self) -> bool:
        return self.dialog.drop_var.get() == self.drop_id


class _RecordOption(tk.Frame):
    def __init__(self, parent: tk.Widget, dialog: "BossSettingsDialog", record: str) -> None:
        super().__init__(parent, bg=SURFACE)
        self.dialog = dialog
        self.record = record
        self.dot = RadioDot(
            self,
            dialog.record_var,
            record,
            command=dialog._refresh_summary,
            background=SURFACE,
            size=18,
        )
        self.dot.pack(side="left", padx=(0, 4))
        self.label = tk.Label(
            self,
            text=record,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            cursor="hand2",
        )
        self.label.pack(side="left")
        self.label.bind("<Button-1>", self._click)
        self.refresh()

    def _click(self, _event=None) -> None:
        self.dialog.record_var.set(self.record)

    def refresh(self) -> None:
        selected = self.dialog.record_var.get() == self.record
        background = ACCENT_SOFT if selected else SURFACE
        self.configure(bg=background)
        self.label.configure(bg=background, fg=ACCENT if selected else TEXT)
        self.dot.set_background(background)


class BossSettingsDialog(tk.Toplevel):
    """Single-stage, sweep-only configuration for Boss Elimination."""

    def __init__(
        self,
        parent,
        task: TaskSpec,
        stage: str,
        config: dict[str, Any],
        on_save: Callable[[str, dict[str, Any]], None],
    ) -> None:
        super().__init__(parent)
        self.app = parent
        self.task = task
        self.on_save_callback = on_save
        if stage not in BOSS_STAGE_NAMES:
            stage = BOSS_CROSSROAD_STAGE
        self.stage_var = tk.StringVar(value=stage)
        self.count_var = tk.StringVar(value=str(config.get("count", 1)))
        self.ticket_var = tk.BooleanVar(value=bool(config.get("use_tickets", False)))
        self.potion_var = tk.BooleanVar(
            value=bool(config.get("use_stamina_potions", False))
        )
        self.record_var = tk.StringVar(
            value=str(config.get("battle_record", "01"))
        )
        if self.record_var.get() not in BOSS_BATTLE_RECORDS:
            self.record_var.set("01")
        self.drop_var = tk.StringVar(
            value=str(config.get("drop_range", "drop_4"))
        )
        if self.drop_var.get() not in BOSS_DROP_RANGES:
            self.drop_var.set("drop_4")

        self.title("首领剿灭 · 扫荡设置")
        self.configure(bg=SURFACE)
        try:
            if getattr(parent, "icon_photo", None) is not None:
                self.iconphoto(False, parent.icon_photo)
        except (tk.TclError, AttributeError):
            pass
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        self.stage_rows: list[_StageRow] = []
        self.drop_rows: list[_DropRangeRow] = []
        self.record_rows: list[_RecordOption] = []
        self._build()
        self._center_on_parent(940, 650)
        self.grab_set()
        self.after(50, self._focus_stage)

        self.stage_var.trace_add("write", self._on_stage_variable_changed)
        self.drop_var.trace_add("write", self._on_drop_changed)
        self.record_var.trace_add("write", self._on_record_changed)
        self.count_var.trace_add("write", self._on_count_changed)
        self.ticket_var.trace_add("write", self._on_check_changed)
        self.potion_var.trace_add("write", self._on_check_changed)

        self._refresh_defaults()
        self.bind("<Escape>", lambda _e: self.cancel())

    # -- UI ----------------------------------------------------------------

    def _build(self) -> None:
        container = tk.Frame(self, bg=SURFACE)
        container.pack(fill="both", expand=True, padx=22, pady=18)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(1, weight=1)

        header = tk.Frame(container, bg=SURFACE)
        header.grid(row=0, column=0, sticky="ew")
        badge = tk.Canvas(header, width=40, height=40, bg=SURFACE, highlightthickness=0)
        badge.pack(side="left")
        badge.create_polygon(
            rounded_rect_points(1, 1, 39, 39, 11),
            smooth=True,
            splinesteps=24,
            fill=ACCENT_SOFT,
            outline=ACCENT_SOFT,
        )
        badge.create_text(
            20, 20, text=f"{self.task.number:02d}", fill=ACCENT, font=(FONT_FAMILY, 11, "bold")
        )
        title_box = tk.Frame(header, bg=SURFACE)
        title_box.pack(side="left", padx=(12, 0))
        tk.Label(
            title_box,
            text="首领剿灭 · 扫荡设置",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT_FAMILY, 13, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="只执行扫荡，不进入战斗。一次只选择一个关卡。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(container, bg=SURFACE)
        body.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        body.grid_columnconfigure(0, weight=0, minsize=500)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self._build_stage_panel(body)
        self._build_option_panel(body)

        footer = tk.Frame(container, bg=SURFACE)
        footer.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        self.feedback = tk.Label(
            footer,
            text="",
            bg=SURFACE,
            fg=WARNING,
            font=FONT_SMALL,
            anchor="w",
        )
        self.feedback.pack(side="left")
        RoundedButton(
            footer,
            "取消",
            self.cancel,
            kind="secondary",
            width=84,
            height=34,
            font=FONT_SMALL,
        ).pack(side="right")
        RoundedButton(
            footer,
            "保存",
            self.save,
            kind="primary",
            width=98,
            height=34,
            font=FONT_SMALL_BOLD,
        ).pack(side="right", padx=(0, 8))

    def _build_stage_panel(self, parent: tk.Widget) -> None:
        outer = tk.Frame(
            parent,
            bg=SURFACE,
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
        )
        outer.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        inner = tk.Frame(outer, bg=SURFACE)
        inner.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(
            inner,
            text="选择关卡",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            inner,
            text="可勾选范围：1-16 + 十字路往事",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x", pady=(2, 8))
        grid = tk.Frame(inner, bg=SURFACE)
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        for index, name in enumerate(BOSS_STAGE_NAMES):
            column = 0 if index < 9 else 1
            row = index if index < 9 else index - 9
            option = _StageRow(grid, self, name, index + 1)
            option.grid(row=row, column=column, sticky="ew", padx=(0, 4), pady=1)
            self.stage_rows.append(option)

    def _build_option_panel(self, parent: tk.Widget) -> None:
        outer = tk.Frame(
            parent,
            bg=SURFACE,
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
        )
        outer.grid(row=0, column=1, sticky="nsew")
        inner = tk.Frame(outer, bg=SURFACE)
        inner.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(
            inner,
            text="执行设置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")

        count_row = tk.Frame(inner, bg=SURFACE)
        count_row.pack(fill="x", pady=(10, 4))
        tk.Label(
            count_row,
            text="执行次数",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(side="left")
        tk.Label(
            count_row,
            text="次",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
        ).pack(side="right")
        self.count_spin = ttk.Spinbox(
            count_row,
            from_=1,
            to=999,
            width=6,
            textvariable=self.count_var,
            font=FONT_BODY,
            justify="right",
        )
        self.count_spin.pack(side="right", padx=(0, 6))
        tk.Label(
            count_row,
            text="",
            bg=SURFACE,
        ).pack(side="left", padx=(0, 0))

        self._check_row(inner, self.ticket_var, "次数用尽后使用次数券")
        self._check_row(inner, self.potion_var, "体力不足时使用体力药（备用能源）")

        tk.Label(
            inner,
            text="作战记录",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", pady=(8, 0))
        records = tk.Frame(inner, bg=SURFACE)
        records.pack(fill="x", pady=(3, 0))
        for record in BOSS_BATTLE_RECORDS:
            option = _RecordOption(records, self, record)
            option.pack(side="left", padx=(0, 10))
            self.record_rows.append(option)

        tk.Label(
            inner,
            text="掉落范围（仅十字路往事）",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", pady=(8, 0))
        drop_grid = tk.Frame(inner, bg=SURFACE)
        drop_grid.pack(fill="x", pady=(3, 0))
        drop_grid.grid_columnconfigure(0, weight=1)
        drop_grid.grid_columnconfigure(1, weight=1)
        for index, drop_id in enumerate(BOSS_DROP_RANGE_ORDER):
            row = index // 2
            column = index % 2
            option = _DropRangeRow(drop_grid, self, drop_id)
            option.grid(row=row, column=column, sticky="w", padx=(0, 5), pady=2)
            self.drop_rows.append(option)

        self.summary = tk.Label(
            inner,
            text="",
            bg="#F7FAFE",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=390,
            padx=10,
            pady=8,
        )
        self.summary.pack(fill="x", pady=(9, 0), side="bottom")

    def _check_row(
        self, parent: tk.Widget, variable: tk.BooleanVar, text: str
    ) -> None:
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=(5, 0))
        checkbox = CheckBox(row, variable, background=SURFACE, size=20)
        checkbox.pack(side="left", padx=(0, 7))
        label = tk.Label(
            row,
            text=text,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            cursor="hand2",
        )
        label.pack(side="left")
        label.bind(
            "<Button-1>",
            lambda _e, v=variable: v.set(not v.get()),
        )

    # -- behavior ----------------------------------------------------------

    def _center_on_parent(self, width: int, height: int) -> None:
        self.update_idletasks()
        x = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - width) // 2)
        y = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _focus_stage(self) -> None:
        self.focus_set()

    def _refresh_defaults(self) -> None:
        self._on_stage_variable_changed()
        self._refresh_summary()

    def _on_stage_variable_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.stage_rows:
            row.refresh()
        enabled = self.stage_var.get() == BOSS_CROSSROAD_STAGE
        for row in self.drop_rows:
            row.set_enabled(enabled)
            row.refresh()
        self._refresh_summary()

    def _on_drop_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.drop_rows:
            row.refresh()
        self._refresh_summary()

    def _on_record_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.record_rows:
            row.refresh()
        self._refresh_summary()

    def _on_count_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        self._refresh_summary()

    def _on_check_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        self._refresh_summary()

    def _summary_text(self) -> str:
        count = self.count_var.get().strip() or "1"
        stage = self.stage_var.get()
        lines = [
            f"将扫荡“{stage}” {count} 次；作战记录 {self.record_var.get()}。",
            "次数用尽后：" + ("使用次数券" if self.ticket_var.get() else "停止") + "。",
            (
                "体力不足时："
                + (
                    "使用体力药（备用能源）"
                    if self.potion_var.get()
                    else "停止"
                )
                + "。"
            ),
        ]
        if stage == BOSS_CROSSROAD_STAGE:
            lines.append(
                "掉落范围："
                + BOSS_DROP_RANGES[self.drop_var.get()]["game_label"]
                + "。"
            )
        lines.append("仅执行扫荡，不进入战斗。")
        return "\n".join(lines)

    def _refresh_summary(self) -> None:
        if hasattr(self, "summary"):
            self.summary.configure(text=self._summary_text())

    def save(self) -> None:
        try:
            count = int(self.count_var.get().strip())
        except (TypeError, ValueError):
            self.feedback.configure(text="执行次数必须是 1-999 的整数")
            return
        if not 1 <= count <= 999:
            self.feedback.configure(text="执行次数必须是 1-999 的整数")
            return
        stage = self.stage_var.get()
        if stage not in BOSS_STAGE_NAMES:
            self.feedback.configure(text="请选择关卡")
            return
        if self.record_var.get() not in BOSS_BATTLE_RECORDS:
            self.feedback.configure(text="请选择作战记录")
            return
        if self.drop_var.get() not in BOSS_DROP_RANGES:
            self.feedback.configure(text="请选择掉落范围")
            return
        config = {
            "count": count,
            "use_tickets": bool(self.ticket_var.get()),
            "use_stamina_potions": bool(self.potion_var.get()),
            "battle_record": self.record_var.get(),
            "drop_range": self.drop_var.get(),
        }
        self.on_save_callback(stage, config)
        self.cancel()

    def cancel(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if getattr(self.app, "boss_dialog", None) is self:
            self.app.boss_dialog = None
        self.destroy()

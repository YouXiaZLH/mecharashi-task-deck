"""Tactical Simulation auto-calculation settings dialog."""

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
    TACTICAL_CHIP_COLOR_ORDER,
    TACTICAL_CHIP_COLORS,
    TACTICAL_CHIP_TYPE_ORDER,
    TACTICAL_CHIP_TYPES,
    TaskSpec,
)

FONT_FAMILY = "Microsoft YaHei UI"
FONT_BODY = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_SMALL_BOLD = (FONT_FAMILY, 9, "bold")
FONT_TINY = (FONT_FAMILY, 8)
FONT_SECTION = (FONT_FAMILY, 11, "bold")

ASSET_DIR = Path(__file__).resolve().parent.parent / "assets"


class _ChipOptionRow(tk.Frame):
    def __init__(
        self,
        parent: tk.Widget,
        dialog: "TacticalSettingsDialog",
        variable: tk.StringVar,
        value: str,
        label: str,
        icon_name: str,
        *,
        icon_size: int = 56,
    ) -> None:
        super().__init__(parent, bg=SURFACE, cursor="hand2")
        self.dialog = dialog
        self.variable = variable
        self.value = value
        self.label_text = label
        self.icon_image: tk.PhotoImage | None = None
        self.icon_path = ASSET_DIR / icon_name
        self.icon = tk.Label(self, bg=SURFACE, bd=0)
        if self.icon_path.is_file():
            try:
                original = tk.PhotoImage(file=str(self.icon_path))
                factor = max(1, original.width() // icon_size)
                if factor > 1:
                    original = original.subsample(factor)
                self.icon_image = original
                self.icon.configure(image=self.icon_image)
            except tk.TclError:
                self.icon.configure(text="◆", fg=TEXT, font=FONT_BODY)
        else:
            self.icon.configure(text="◆", fg=TEXT, font=FONT_BODY)
        self.icon.pack(side="left", padx=(2, 6), pady=3)
        self.dot = RadioDot(
            self,
            variable,
            value,
            command=dialog._refresh_summary,
            background=SURFACE,
            size=17,
        )
        self.dot.pack(side="left", padx=(0, 4))
        self.label = tk.Label(
            self,
            text=label,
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
        self.variable.set(self.value)
        self.dialog._refresh_summary()

    def refresh(self) -> None:
        selected = self.variable.get() == self.value
        background = ACCENT_SOFT if selected else SURFACE
        self.configure(bg=background)
        self.icon.configure(bg=background)
        self.label.configure(bg=background, fg=ACCENT if selected else TEXT)
        self.dot.set_background(background)


class TacticalSettingsDialog(tk.Toplevel):
    def __init__(
        self,
        parent,
        task: TaskSpec,
        config: dict[str, Any],
        on_save: Callable[[str, str, dict[str, Any]], None],
    ) -> None:
        super().__init__(parent)
        self.app = parent
        self.task = task
        self.on_save_callback = on_save
        self.type_var = tk.StringVar(
            value=str(config.get("chip_type", "gamma_plus"))
        )
        if self.type_var.get() not in TACTICAL_CHIP_TYPES:
            self.type_var.set("gamma_plus")
        self.color_var = tk.StringVar(value=str(config.get("chip_color", "red")))
        if self.color_var.get() not in TACTICAL_CHIP_COLORS:
            self.color_var.set("red")
        self.count_var = tk.StringVar(value=str(config.get("count", 1)))
        self.ticket_var = tk.BooleanVar(value=bool(config.get("use_tickets", False)))
        self.potion_var = tk.BooleanVar(
            value=bool(config.get("use_stamina_potions", False))
        )

        self.title("战术模拟 · 自动演算设置")
        self.configure(bg=SURFACE)
        try:
            if getattr(parent, "icon_photo", None) is not None:
                self.iconphoto(False, parent.icon_photo)
        except (tk.TclError, AttributeError):
            pass
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        self.type_rows: list[_ChipOptionRow] = []
        self.color_rows: list[_ChipOptionRow] = []
        self._build()
        self._center_on_parent(920, 630)
        self.grab_set()

        self.type_var.trace_add("write", self._on_type_changed)
        self.color_var.trace_add("write", self._on_color_changed)
        self.count_var.trace_add("write", self._on_count_changed)
        self.ticket_var.trace_add("write", self._on_check_changed)
        self.potion_var.trace_add("write", self._on_check_changed)
        self._refresh_summary()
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
            20,
            20,
            text=f"{self.task.number:02d}",
            fill=ACCENT,
            font=(FONT_FAMILY, 11, "bold"),
        )
        title_box = tk.Frame(header, bg=SURFACE)
        title_box.pack(side="left", padx=(12, 0))
        tk.Label(
            title_box,
            text="战术模拟 · 自动演算设置",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT_FAMILY, 13, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="只执行自动演算，不进入关卡战斗。",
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

        self._build_chip_panel(body)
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

    def _build_chip_panel(self, parent: tk.Widget) -> None:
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
            text="芯片选择 1 · 类型",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        grid = tk.Frame(inner, bg=SURFACE)
        grid.pack(fill="x", pady=(6, 0))
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        for index, chip_type in enumerate(TACTICAL_CHIP_TYPE_ORDER):
            info = TACTICAL_CHIP_TYPES[chip_type]
            row = _ChipOptionRow(
                grid,
                self,
                self.type_var,
                chip_type,
                info["label"],
                info["icon"],
                icon_size=56,
            )
            row.grid(
                row=index // 2,
                column=index % 2,
                sticky="ew",
                padx=(0, 4),
                pady=1,
            )
            self.type_rows.append(row)

        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=(10, 8))
        tk.Label(
            inner,
            text="芯片选择 2 · 颜色",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        colors = tk.Frame(inner, bg=SURFACE)
        colors.pack(fill="x", pady=(6, 0))
        for chip_color in TACTICAL_CHIP_COLOR_ORDER:
            info = TACTICAL_CHIP_COLORS[chip_color]
            row = _ChipOptionRow(
                colors,
                self,
                self.color_var,
                chip_color,
                info["label"],
                info["icon"],
                icon_size=56,
            )
            row.pack(fill="x", pady=1)
            self.color_rows.append(row)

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

        self._check_row(inner, self.ticket_var, "次数用尽后使用次数券")
        self._check_row(inner, self.potion_var, "体力不足时使用体力药（备用能源）")

        tk.Label(
            inner,
            text=(
                "每次自动演算消耗 10 点体力；免费演算次数用尽后消耗 1 张次数券。"
                "次数券与体力药都只在你勾选后才会确认使用，不会使用纯晶兑换。"
            ),
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=390,
        ).pack(fill="x", pady=(12, 0))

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
        label.bind("<Button-1>", lambda _e, v=variable: v.set(not v.get()))

    # -- behavior ----------------------------------------------------------

    def _center_on_parent(self, width: int, height: int) -> None:
        self.update_idletasks()
        x = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - width) // 2)
        y = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_type_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.type_rows:
            row.refresh()
        self._refresh_summary()

    def _on_color_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.color_rows:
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
        type_info = TACTICAL_CHIP_TYPES[self.type_var.get()]
        color_info = TACTICAL_CHIP_COLORS[self.color_var.get()]
        count = self.count_var.get().strip() or "1"
        return "\n".join(
            [
                f"将自动演算 {count} 次；芯片 {type_info['label']} / {color_info['label']}。",
                "次数用尽后："
                + ("使用次数券" if self.ticket_var.get() else "停止")
                + "。",
                "体力不足时："
                + (
                    "使用体力药（备用能源）"
                    if self.potion_var.get()
                    else "停止"
                )
                + "。",
                "仅执行自动演算，不进入关卡战斗。",
            ]
        )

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
        chip_type = self.type_var.get()
        chip_color = self.color_var.get()
        if chip_type not in TACTICAL_CHIP_TYPES or chip_color not in TACTICAL_CHIP_COLORS:
            self.feedback.configure(text="请选择芯片类型和颜色")
            return
        config = {
            "count": count,
            "use_tickets": bool(self.ticket_var.get()),
            "use_stamina_potions": bool(self.potion_var.get()),
            "chip_type": chip_type,
            "chip_color": chip_color,
        }
        self.on_save_callback(chip_type, chip_color, config)
        self.cancel()

    def cancel(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if getattr(self.app, "tactical_dialog", None) is self:
            self.app.tactical_dialog = None
        self.destroy()

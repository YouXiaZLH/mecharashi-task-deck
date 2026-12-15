"""Memory Storm sweep settings dialog."""

from __future__ import annotations

import tkinter as tk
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
    MEMORY_MODES,
    MEMORY_MODE_ORDER,
    TaskSpec,
)

FONT_FAMILY = "Microsoft YaHei UI"
FONT_BODY = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_SMALL_BOLD = (FONT_FAMILY, 9, "bold")
FONT_TINY = (FONT_FAMILY, 8)
FONT_SECTION = (FONT_FAMILY, 11, "bold")


class _ModeRow(tk.Frame):
    def __init__(
        self,
        parent: tk.Widget,
        variable: tk.StringVar,
        value: str,
        label: str,
        *,
        note: str = "",
        on_select: Callable[[], None],
    ) -> None:
        super().__init__(parent, bg=SURFACE, cursor="hand2")
        self.variable = variable
        self.value = value
        self.note = note
        self.on_select = on_select
        self.dot = RadioDot(
            self,
            variable,
            value,
            command=self._handle,
            background=SURFACE,
            size=18,
        )
        self.dot.pack(side="left", padx=(2, 6))
        self.label = tk.Label(
            self,
            text=label,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY,
            anchor="w",
        )
        self.label.pack(side="left", fill="x", expand=True)
        for widget in (self, self.label):
            widget.bind("<Button-1>", self._handle)
        self.refresh()

    def _handle(self, _event=None) -> None:
        self.variable.set(self.value)
        self.on_select()

    def refresh(self) -> None:
        selected = self.variable.get() == self.value
        background = ACCENT_SOFT if selected else SURFACE
        self.configure(bg=background)
        self.label.configure(bg=background, fg=ACCENT if selected else TEXT)
        self.dot.set_background(background)


class MemorySettingsDialog(tk.Toplevel):
    def __init__(
        self,
        parent,
        task: TaskSpec,
        config: dict[str, Any],
        on_save: Callable[[str, dict[str, Any]], None],
    ) -> None:
        super().__init__(parent)
        self.app = parent
        self.task = task
        self.on_save_callback = on_save
        self.mode_var = tk.StringVar(value=str(config.get("mode", "storm")))
        if self.mode_var.get() not in MEMORY_MODES:
            self.mode_var.set("storm")
        self.count_var = tk.StringVar(value=str(config.get("count", 1)))
        self.potion_var = tk.BooleanVar(
            value=bool(config.get("use_stamina_potions", False))
        )

        self.title("记忆风暴 · 扫荡设置")
        self.configure(bg=SURFACE)
        try:
            if getattr(parent, "icon_photo", None) is not None:
                self.iconphoto(False, parent.icon_photo)
        except (tk.TclError, AttributeError):
            pass
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        self.mode_rows: list[_ModeRow] = []
        self._build()
        self._center_on_parent(900, 560)
        self.grab_set()

        self.mode_var.trace_add("write", self._on_mode_changed)
        self.count_var.trace_add("write", self._on_count_changed)
        self.potion_var.trace_add("write", self._on_check_changed)
        self._refresh_summary()
        self.bind("<Escape>", lambda _e: self.cancel())

    # -- layout ------------------------------------------------------------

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
            text="记忆风暴 · 扫荡设置",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT_FAMILY, 13, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="只执行扫荡，不进入战斗；模式只点最外层。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(container, bg=SURFACE)
        body.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self._build_mode_panel(body)
        self._build_option_panel(body)

        footer = tk.Frame(container, bg=SURFACE)
        footer.grid(row=2, column=0, sticky="ew", pady=(12, 0))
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

    def _build_mode_panel(self, parent: tk.Widget) -> None:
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
            text="模式（只点最外层）",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            inner,
            text="请选择游戏左侧菜单最外层的模式条目。",
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
            wraplength=370,
        ).pack(fill="x", pady=(3, 9))
        for mode in MEMORY_MODE_ORDER:
            row = _ModeRow(
                inner,
                self.mode_var,
                mode,
                MEMORY_MODES[mode]["label"],
                on_select=self._refresh_summary,
            )
            row.pack(fill="x", pady=2)
            self.mode_rows.append(row)
        tk.Label(
            inner,
            text=(
                "选择“联军特训”时只点击该外层条目，不切换游戏里的"
                "“常规模式 / 无尽模式”子模式。"
            ),
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=370,
        ).pack(fill="x", pady=(14, 0))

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

        self._check_row(inner)

        tk.Label(
            inner,
            text=(
                "每次扫荡消耗 40 点体力；体力不足时只会使用备用能源，"
                "不会使用纯晶兑换，也不会点击“战斗”。"
            ),
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=330,
        ).pack(fill="x", pady=(12, 0))

        self.summary = tk.Label(
            inner,
            text="",
            bg="#F7FAFE",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=330,
            padx=10,
            pady=8,
        )
        self.summary.pack(fill="x", pady=(9, 0), side="bottom")

    def _check_row(self, parent: tk.Widget) -> None:
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=(5, 0))
        checkbox = CheckBox(row, self.potion_var, background=SURFACE, size=20)
        checkbox.pack(side="left", padx=(0, 7))
        label = tk.Label(
            row,
            text="体力不足时使用体力药（备用能源）",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            cursor="hand2",
        )
        label.pack(side="left")
        label.bind("<Button-1>", lambda _e: self.potion_var.set(not self.potion_var.get()))

    # -- behavior ----------------------------------------------------------

    def _center_on_parent(self, width: int, height: int) -> None:
        self.update_idletasks()
        x = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - width) // 2)
        y = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _on_mode_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.mode_rows:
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
        mode_label = MEMORY_MODES[self.mode_var.get()]["label"]
        count = self.count_var.get().strip() or "1"
        return "\n".join(
            [
                f"将扫荡：{mode_label}（最外层模式）。",
                f"执行 {count} 次；体力不足时："
                + (
                    "使用体力药（备用能源）"
                    if self.potion_var.get()
                    else "停止"
                )
                + "。",
                "只执行扫荡，不进入关卡战斗。",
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
        mode = self.mode_var.get()
        if mode not in MEMORY_MODES:
            self.feedback.configure(text="请选择记忆风暴模式")
            return
        config = {
            "count": count,
            "use_stamina_potions": bool(self.potion_var.get()),
            "mode": mode,
        }
        self.on_save_callback(mode, config)
        self.cancel()

    def cancel(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if getattr(self.app, "memory_dialog", None) is self:
            self.app.memory_dialog = None
        self.destroy()

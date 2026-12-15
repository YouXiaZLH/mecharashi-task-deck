"""Frontline Trial sweep settings dialog."""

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
    FRONTIER_CATEGORIES,
    FRONTIER_CATEGORY_ORDER,
    FRONTIER_STAGES,
    FRONTIER_SWEEP_CONTENTS,
    FRONTIER_SWEEP_CONTENT_ORDER,
    TaskSpec,
)

FONT_FAMILY = "Microsoft YaHei UI"
FONT_BODY = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_SMALL_BOLD = (FONT_FAMILY, 9, "bold")
FONT_TINY = (FONT_FAMILY, 8)
FONT_SECTION = (FONT_FAMILY, 11, "bold")


class _RadioRow(tk.Frame):
    def __init__(
        self,
        parent: tk.Widget,
        dialog: "FrontlineSettingsDialog",
        variable: tk.StringVar,
        value: str,
        label: str,
        *,
        category_row: bool = False,
        command: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent, bg=SURFACE, cursor="hand2")
        self.dialog = dialog
        self.variable = variable
        self.value = value
        self.command = command
        self.category_row = category_row
        self.dot = RadioDot(
            self,
            variable,
            value,
            command=self._select,
            background=SURFACE,
            size=17,
        )
        self.dot.pack(side="left", padx=(2, 6))
        self.label = tk.Label(
            self,
            text=label,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY if category_row else FONT_SMALL,
            anchor="w",
        )
        self.label.pack(side="left", fill="x", expand=True)
        for widget in (self, self.label):
            widget.bind("<Button-1>", self._select)
        self.refresh()

    def _select(self, _event=None) -> None:
        self.variable.set(self.value)
        self.dialog._refresh_summary()
        if self.command is not None:
            self.command()

    def refresh(self) -> None:
        selected = self.variable.get() == self.value
        background = ACCENT_SOFT if selected else SURFACE
        self.configure(bg=background)
        self.label.configure(bg=background, fg=ACCENT if selected else TEXT)
        self.dot.set_background(background)


class FrontlineSettingsDialog(tk.Toplevel):
    def __init__(
        self,
        parent,
        task: TaskSpec,
        config: dict[str, Any],
        on_save: Callable[[str, str, str, dict[str, Any]], None],
    ) -> None:
        super().__init__(parent)
        self.app = parent
        self.task = task
        self.on_save_callback = on_save
        self.category_var = tk.StringVar(
            value=str(config.get("category", "component"))
        )
        if self.category_var.get() not in FRONTIER_CATEGORIES:
            self.category_var.set("component")
        self.stage_var = tk.StringVar(
            value=str(config.get("stage", "chase_retreat"))
        )
        self.sweep_content_var = tk.StringVar(
            value=str(config.get("sweep_content", "comprehensive"))
        )
        if self.sweep_content_var.get() not in FRONTIER_SWEEP_CONTENTS:
            self.sweep_content_var.set("comprehensive")
        self._normalize_stage()
        self.count_var = tk.StringVar(value=str(config.get("count", 1)))
        self.ticket_var = tk.BooleanVar(value=bool(config.get("use_tickets", False)))
        self.potion_var = tk.BooleanVar(
            value=bool(config.get("use_stamina_potions", False))
        )

        self.title("前线试炼 · 扫荡设置")
        self.configure(bg=SURFACE)
        try:
            if getattr(parent, "icon_photo", None) is not None:
                self.iconphoto(False, parent.icon_photo)
        except (tk.TclError, AttributeError):
            pass
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        self.category_rows: list[_RadioRow] = []
        self.content_rows: list[_RadioRow] = []
        self.stage_rows: list[_RadioRow] = []
        self._build()
        self._center_on_parent(980, 700)
        self.grab_set()

        self.category_var.trace_add("write", self._on_category_changed)
        self.stage_var.trace_add("write", self._on_stage_changed)
        self.sweep_content_var.trace_add("write", self._on_content_changed)
        self.count_var.trace_add("write", self._on_count_changed)
        self.ticket_var.trace_add("write", self._on_check_changed)
        self.potion_var.trace_add("write", self._on_check_changed)
        self._rebuild_stage_list()
        self._refresh_summary()
        self.bind("<Escape>", lambda _e: self.cancel())

    # -- layout ------------------------------------------------------------

    def _normalize_stage(self) -> None:
        stages = FRONTIER_CATEGORIES[self.category_var.get()]["stages"]
        if self.stage_var.get() not in stages:
            self.stage_var.set(stages[0])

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
            text="前线试炼 · 扫荡设置",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT_FAMILY, 13, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="只执行扫荡，不进入关卡战斗。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(container, bg=SURFACE)
        body.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        body.grid_columnconfigure(0, weight=0, minsize=520)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self._build_stage_panel(body)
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
            text="试炼类别",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        categories = tk.Frame(inner, bg=SURFACE)
        categories.pack(fill="x", pady=(6, 0))
        for category in FRONTIER_CATEGORY_ORDER:
            info = FRONTIER_CATEGORIES[category]
            row = _RadioRow(
                categories,
                self,
                self.category_var,
                category,
                f"{info['label']}（{len(info['stages'])} 关）",
                category_row=True,
                command=self._rebuild_stage_list,
            )
            row.pack(fill="x", pady=1)
            self.category_rows.append(row)

        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=(10, 8))
        self.stage_heading = tk.Label(
            inner,
            text="关卡",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        )
        self.stage_heading.pack(fill="x")
        self.stage_frame = tk.Frame(inner, bg=SURFACE)
        self.stage_frame.pack(fill="x", pady=(6, 0))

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
            text="扫荡内容",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        contents = tk.Frame(inner, bg=SURFACE)
        contents.pack(fill="x", pady=(6, 0))
        contents.grid_columnconfigure(0, weight=1)
        contents.grid_columnconfigure(1, weight=1)
        for index, content in enumerate(FRONTIER_SWEEP_CONTENT_ORDER):
            info = FRONTIER_SWEEP_CONTENTS[content]
            row = _RadioRow(
                contents,
                self,
                self.sweep_content_var,
                content,
                info["label"],
            )
            row.grid(
                row=index // 2,
                column=index % 2,
                sticky="ew",
                padx=(0, 4),
                pady=1,
            )
            self.content_rows.append(row)

        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=(10, 8))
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
                "每次扫荡消耗 20 点体力；今日免费次数用尽后消耗 1 张次数券。"
                "次数券与体力药都只在你勾选后才会确认使用，不会使用纯晶兑换。"
                "“重型组件寻获”未解锁时执行器会停止。"
            ),
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=380,
        ).pack(fill="x", pady=(12, 0))

        self.summary = tk.Label(
            inner,
            text="",
            bg="#F7FAFE",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=380,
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

    def _rebuild_stage_list(self) -> None:
        if not hasattr(self, "stage_frame"):
            return
        for child in self.stage_frame.winfo_children():
            child.destroy()
        self.stage_rows = []
        category = self.category_var.get()
        info = FRONTIER_CATEGORIES[category]
        self.stage_heading.configure(text=f"关卡 · {info['label']}")
        for index, stage in enumerate(info["stages"]):
            row = _RadioRow(
                self.stage_frame,
                self,
                self.stage_var,
                stage,
                FRONTIER_STAGES[stage]["label"],
            )
            row.grid(
                row=index // 2,
                column=index % 2,
                sticky="ew",
                padx=(0, 4),
                pady=1,
            )
            self.stage_rows.append(row)
        for index in (0, 1):
            self.stage_frame.grid_columnconfigure(index, weight=1)
        for row in self.category_rows:
            row.configure(highlightthickness=0)

    def _on_category_changed(self, *_args) -> None:
        if not hasattr(self, "stage_heading"):
            return
        self._normalize_stage()
        self._rebuild_stage_list()
        self._refresh_category_highlight()
        self._refresh_summary()

    def _refresh_category_highlight(self) -> None:
        for row in self.category_rows:
            row.refresh()

    def _on_stage_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.stage_rows:
            row.refresh()
        self._refresh_summary()

    def _on_content_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        for row in self.content_rows:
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
        category = self.category_var.get()
        stage = self.stage_var.get()
        content = self.sweep_content_var.get()
        count = self.count_var.get().strip() or "1"
        return "\n".join(
            [
                f"将扫荡：{FRONTIER_CATEGORIES[category]['label']} / "
                f"{FRONTIER_STAGES[stage]['label']} · "
                f"{FRONTIER_SWEEP_CONTENTS[content]['label']}。",
                f"执行 {count} 次；次数用尽后："
                + ("使用次数券" if self.ticket_var.get() else "停止")
                + "。",
                "体力不足时："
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
        category = self.category_var.get()
        if category not in FRONTIER_CATEGORIES:
            self.feedback.configure(text="请选择试炼类别")
            return
        stage = self.stage_var.get()
        if stage not in FRONTIER_CATEGORIES[category]["stages"]:
            self.feedback.configure(text="请选择当前类别下的关卡")
            return
        content = self.sweep_content_var.get()
        if content not in FRONTIER_SWEEP_CONTENTS:
            self.feedback.configure(text="请选择扫荡内容")
            return
        config = {
            "count": count,
            "use_tickets": bool(self.ticket_var.get()),
            "use_stamina_potions": bool(self.potion_var.get()),
            "category": category,
            "stage": stage,
            "sweep_content": content,
        }
        self.on_save_callback(category, stage, content, config)
        self.cancel()

    def cancel(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if getattr(self.app, "frontline_dialog", None) is self:
            self.app.frontline_dialog = None
        self.destroy()

"""Backpack settings dialog.

Selects the category/target and the number of executions.  Random-A can be
crafted automatically: it reads material counts, fills four slots, clicks
“制作” and handles the reward screen.  Other backpacks remain verify-only.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any, Callable

from .backpack_data import (
    DEFAULT_BACKPACK_CATEGORY,
    DEFAULT_BACKPACK_TARGET,
    backpack_categories,
    load_backpack_catalog,
)
from .gui_widgets import (
    ACCENT,
    ACCENT_SOFT,
    BORDER,
    MUTED,
    SUBTLE,
    SURFACE,
    TEXT,
    WARNING,
    RadioDot,
    RoundedButton,
    rounded_rect_points,
)
from .task_model import TaskSpec

FONT_FAMILY = "Microsoft YaHei UI"
FONT_BODY = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_SMALL_BOLD = (FONT_FAMILY, 9, "bold")
FONT_TINY = (FONT_FAMILY, 8)
FONT_SECTION = (FONT_FAMILY, 11, "bold")

ROOT = Path(__file__).resolve().parent.parent
BACKPACK_ASSET_ROOT = ROOT / "backpacks"


class _CategoryRow(tk.Frame):
    def __init__(
        self,
        parent: tk.Widget,
        variable: tk.StringVar,
        value: str,
        label: str,
        on_select: Callable[[], None],
    ) -> None:
        super().__init__(parent, bg=SURFACE, cursor="hand2")
        self.variable = variable
        self.value = value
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


class BackpackSettingsDialog(tk.Toplevel):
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
        self.catalog = load_backpack_catalog()
        self.categories = backpack_categories(self.catalog)
        self.category_var = tk.StringVar(
            value=str(config.get("category", DEFAULT_BACKPACK_CATEGORY))
        )
        if self.category_var.get() not in {
            category["key"] for category in self.categories
        }:
            self.category_var.set(self.categories[0]["key"])
        self.count_var = tk.StringVar(value=str(config.get("count", 1)))
        self.craft_var = tk.BooleanVar(value=bool(config.get("craft", True)))
        self.target_var = tk.StringVar()
        self.target_entries: dict[str, dict[str, Any]] = {}
        self.preview_image: tk.PhotoImage | None = None
        self.category_rows: list[_CategoryRow] = []

        self.title("背包制作 · 设置")
        self.configure(bg=SURFACE)
        try:
            if getattr(parent, "icon_photo", None) is not None:
                self.iconphoto(False, parent.icon_photo)
        except (tk.TclError, AttributeError):
            pass
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        self._build()
        self._center_on_parent(920, 690)
        self.grab_set()

        self.category_var.trace_add("write", self._on_category_changed)
        self.target_var.trace_add("write", self._on_target_changed)
        self.count_var.trace_add("write", self._on_count_changed)
        self.craft_var.trace_add("write", self._on_craft_changed)
        initial_target = str(config.get("target", DEFAULT_BACKPACK_TARGET))
        self._refresh_target_choices(initial_target)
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
            text="背包制作 · 设置",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT_FAMILY, 13, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="随机A级背包可自动选材制作；其他背包只打开详情校验。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(container, bg=SURFACE)
        body.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        self._build_category_panel(body)
        self._build_target_panel(body)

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

    def _build_category_panel(self, parent: tk.Widget) -> None:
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
            text="分类",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            inner,
            text="游戏左侧“背包制作”的五个分类。",
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x", pady=(3, 9))
        for category in self.categories:
            row = _CategoryRow(
                inner,
                self.category_var,
                str(category["key"]),
                str(category["label"]),
                self._on_category_changed,
            )
            row.pack(fill="x", pady=2)
            self.category_rows.append(row)

    def _build_target_panel(self, parent: tk.Widget) -> None:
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
            text="目标背包",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            inner,
            text="对应游戏左侧列表中的条目。",
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x", pady=(3, 7))

        self.target_box = ttk.Combobox(
            inner,
            textvariable=self.target_var,
            state="readonly",
            font=FONT_BODY,
            width=38,
        )
        self.target_box.pack(fill="x")
        self.target_box.bind("<<ComboboxSelected>>", self._on_target_changed)

        self.preview_label = tk.Label(
            inner,
            bg="#F8FAFD",
            fg=MUTED,
            font=FONT_TINY,
            width=44,
            height=8,
            anchor="center",
            justify="center",
        )
        self.preview_label.pack(fill="x", pady=(10, 0))

        self.craft_check = tk.Checkbutton(
            inner,
            text="实际制作（仅对随机A级背包生效）",
            variable=self.craft_var,
            bg=SURFACE,
            fg=TEXT,
            activebackground=SURFACE,
            activeforeground=ACCENT,
            selectcolor="#F8FAFD",
            font=FONT_SMALL_BOLD,
            anchor="w",
            highlightthickness=0,
            bd=0,
        )
        self.craft_check.pack(fill="x", pady=(8, 0))

        count_row = tk.Frame(inner, bg=SURFACE)
        count_row.pack(fill="x", pady=(10, 4))
        self.count_label = tk.Label(
            count_row,
            text="重复校验次数",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
        )
        self.count_label.pack(side="left")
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
            inner,
            text=(
                "随机A：读取右侧材料剩余数量，优先选 4 种不同材料，"
                "按从多到少填满 4 格；每次制作后游戏会清空材料格，"
                "脚本会在下一次制作前重新选满 4 格；材料不足时停止。"
                "其他背包：只打开详情并校验，不点击“制作”。"
            ),
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=440,
        ).pack(fill="x", pady=(6, 0))

        self.summary = tk.Label(
            inner,
            text="",
            bg="#F7FAFE",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=440,
            padx=10,
            pady=8,
        )
        self.summary.pack(fill="x", pady=(10, 0))

    # -- behavior ----------------------------------------------------------

    def _center_on_parent(self, width: int, height: int) -> None:
        self.update_idletasks()
        x = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - width) // 2)
        y = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _current_category(self) -> dict[str, Any]:
        key = self.category_var.get()
        for category in self.categories:
            if category["key"] == key:
                return category
        return self.categories[0]

    def _refresh_target_choices(self, preferred_target: str = "") -> None:
        category = self._current_category()
        self.target_entries = {
            str(item["list_name"]): item for item in category["items"]
        }
        names = list(self.target_entries)
        self.target_box.configure(values=names)
        selected = ""
        for name, item in self.target_entries.items():
            if item["id"] == preferred_target:
                selected = name
                break
        if not selected:
            selected = names[0] if names else ""
        self.target_var.set(selected)
        self._refresh_preview()

    def _current_target(self) -> dict[str, Any] | None:
        return self.target_entries.get(self.target_var.get())

    def _refresh_preview(self) -> None:
        item = self._current_target()
        if item is None:
            self.preview_label.configure(text="没有可选择的背包", image="")
            return
        image_path = BACKPACK_ASSET_ROOT / str(item["header_image"])
        if not image_path.is_file():
            self.preview_label.configure(text=str(item["detail_name"]), image="")
            return
        try:
            image = tk.PhotoImage(file=str(image_path))
            factor = max(1, (image.width() + 429) // 430)
            if factor > 1:
                image = image.subsample(factor)
            self.preview_image = image
            self.preview_label.configure(image=image, text="", width=440, height=8)
        except tk.TclError:
            self.preview_label.configure(text=str(item["detail_name"]), image="")

    def _on_category_changed(self, *_args) -> None:
        if not hasattr(self, "target_box"):
            return
        for row in self.category_rows:
            row.refresh()
        current_target = self._current_target()
        preferred = str(current_target["id"]) if current_target else ""
        self._refresh_target_choices(preferred)
        self._refresh_summary()

    def _on_target_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        self._refresh_preview()
        self._refresh_craft_controls()
        self._refresh_summary()

    def _on_craft_changed(self, *_args) -> None:
        if not hasattr(self, "summary"):
            return
        self._refresh_craft_controls()
        self._refresh_summary()

    def _on_count_changed(self, *_args) -> None:
        if hasattr(self, "summary"):
            self._refresh_summary()

    def _crafts_this_target(self) -> bool:
        item = self._current_target()
        return bool(
            item is not None
            and item.get("id") == "basic_random_a"
            and self.craft_var.get()
        )

    def _refresh_craft_controls(self) -> None:
        if not hasattr(self, "count_label"):
            return
        text = "制作数量" if self._crafts_this_target() else "重复校验次数"
        self.count_label.configure(text=text)

    def _summary_text(self) -> str:
        category = self._current_category()
        item = self._current_target()
        count = self.count_var.get().strip() or "1"
        if item is None:
            return "请选择分类和目标背包。"
        if self._crafts_this_target():
            return "\n".join(
                [
                    f"分类：{category['label']}",
                    f"目标：{item['list_name']}（详情名：{item['detail_name']}）",
                    f"自动选材并制作 {count} 次。",
                    "读取材料剩余数量，优先 4 种不同材料，按从多到少填满 4 格。",
                    "每次制作后游戏会清空材料格，脚本会在下一次制作前重新选材。",
                    "处理“获得道具”界面；材料不足时停止。",
                ]
            )
        return "\n".join(
            [
                f"分类：{category['label']}",
                f"目标：{item['list_name']}（详情名：{item['detail_name']}）",
                f"打开详情并校验 {count} 次。",
                "不点击“制作”，不消耗材料。",
            ]
        )

    def _refresh_summary(self) -> None:
        if hasattr(self, "summary"):
            self.summary.configure(text=self._summary_text())

    def save(self) -> None:
        category = self._current_category()
        item = self._current_target()
        if item is None:
            self.feedback.configure(text="请选择目标背包")
            return
        try:
            count = int(self.count_var.get().strip())
        except (TypeError, ValueError):
            self.feedback.configure(text="次数必须是 1-999 的整数")
            return
        if not 1 <= count <= 999:
            self.feedback.configure(text="次数必须是 1-999 的整数")
            return
        self.on_save_callback(
            str(category["key"]),
            str(item["id"]),
            {"count": count, "craft": bool(self.craft_var.get())},
        )
        self.cancel()

    def cancel(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if getattr(self.app, "backpack_dialog", None) is self:
            self.app.backpack_dialog = None
        self.destroy()

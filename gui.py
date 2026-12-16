"""Visual task dashboard for the Mecharashi helper.

Run with:
    python gui.py

The dashboard persists task selections, mode settings and stage settings,
writes ``task_queue.json`` and hands it to ``task_runner.py``.  Implemented
tasks are "开始游戏" (login), "首领剿灭" (sweep-only), "战术模拟"
(auto-calculation only), "前线试炼" (sweep-only) and "记忆风暴"
(sweep-only).
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Callable

from mecharashi.boss_dialog import BossSettingsDialog
from mecharashi.backpack_data import (
    backpack_item,
    backpack_selection_label,
)
from mecharashi.backpack_dialog import BackpackSettingsDialog
from mecharashi.frontline_dialog import FrontlineSettingsDialog
from mecharashi.memory_dialog import MemorySettingsDialog
from mecharashi.resolution import RESOLUTION_KEYS, RESOLUTION_LABELS
from mecharashi.tactical_dialog import TacticalSettingsDialog
from mecharashi.gui_widgets import (
    ACCENT,
    ACCENT_SOFT,
    BORDER,
    MUTED,
    PAGE_BG,
    SUBTLE,
    SUCCESS,
    SUCCESS_SOFT,
    SURFACE,
    TEXT,
    WARNING,
    WARNING_BORDER,
    WARNING_SOFT,
    CheckBox,
    RoundedButton,
    Tooltip,
    rounded_rect_points,
)
from mecharashi.task_model import (
    BOSS_BATTLE_RECORDS,
    BOSS_CROSSROAD_STAGE,
    BOSS_DROP_RANGES,
    BOSS_STAGE_NAMES,
    DEFAULT_STAGE,
    FRONTIER_CATEGORIES,
    FRONTIER_STAGES,
    FRONTIER_SWEEP_CONTENTS,
    MEMORY_MODES,
    STAGE_TASKS,
    TACTICAL_CHIP_COLORS,
    TACTICAL_CHIP_TYPES,
    TASK_LIST,
    TASKS,
    GuiState,
    TaskSpec,
)
from mecharashi.win32 import ensure_dpi_awareness

PROJECT_ROOT = Path(__file__).resolve().parent
STATE_PATH = PROJECT_ROOT / "gui_state.json"
QUEUE_PATH = PROJECT_ROOT / "task_queue.json"
LOG_PATH = PROJECT_ROOT / "artifacts" / "gui.log"
AUTOMATION_ENTRY = PROJECT_ROOT / "run.py"
TASK_RUNNER_ENTRY = PROJECT_ROOT / "task_runner.py"
WINDOW_TITLE = "哈维船长"
BRAND_NAME = "哈维船长"
BRAND_SUBTITLE = "CAPTAIN HARVEY"

FONT_FAMILY = "Microsoft YaHei UI"
FONT_BODY = (FONT_FAMILY, 10)
FONT_BODY_BOLD = (FONT_FAMILY, 10, "bold")
FONT_SMALL = (FONT_FAMILY, 9)
FONT_SMALL_BOLD = (FONT_FAMILY, 9, "bold")
FONT_TINY = (FONT_FAMILY, 8)
FONT_TITLE = (FONT_FAMILY, 17, "bold")
FONT_SECTION = (FONT_FAMILY, 12, "bold")
FONT_BRAND = (FONT_FAMILY, 13, "bold")
FONT_MONO = ("Consolas", 9)

PAGES = [
    ("run", "一键执行"),
    ("stages", "关卡配置"),
    ("logs", "运行日志"),
    ("settings", "设置"),
]


def _truncate(text: str, length: int = 22) -> str:
    return text if len(text) <= length else text[: length - 1] + "…"


class StageDialog(tk.Toplevel):
    """Modal editor for one task's stage selection."""

    def __init__(
        self,
        parent: "Dashboard",
        task: TaskSpec,
        current_stage: str,
        presets: list[str],
    ) -> None:
        super().__init__(parent)
        self.app = parent
        self.task = task
        self.current_stage = current_stage
        self.presets = list(dict.fromkeys([*presets, current_stage, DEFAULT_STAGE]))
        self.title(f"设置关卡 · {task.label}")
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
        self._center_on_parent(480, 345)
        self.grab_set()
        self.combo.focus_set()
        self.after(50, self._select_text)
        self.bind("<Escape>", lambda _e: self.cancel())
        self.bind("<Return>", lambda _e: self.save())
        self.combo.bind("<Return>", self._on_return)
        self.combo.bind("<KP_Enter>", self._on_return)

    def _build(self) -> None:
        container = tk.Frame(self, bg=SURFACE)
        container.pack(fill="both", expand=True, padx=22, pady=18)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(5, weight=1)

        title_row = tk.Frame(container, bg=SURFACE)
        title_row.grid(row=0, column=0, sticky="ew")
        self._badge(title_row, f"{self.task.number:02d}", 38).pack(side="left")
        title_text = tk.Frame(title_row, bg=SURFACE)
        title_text.pack(side="left", padx=(12, 0))
        tk.Label(
            title_text,
            text=f"设置关卡 · {self.task.label}",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT_FAMILY, 13, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_text,
            text=self.task.description,
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=370,
        ).pack(anchor="w", pady=(3, 0))

        tk.Label(
            container,
            text="关卡",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(20, 6))

        self.stage_var = tk.StringVar(value=self.current_stage)
        self.combo = ttk.Combobox(
            container,
            textvariable=self.stage_var,
            values=self.presets,
            state="normal",
            style="Stage.TCombobox",
            font=FONT_BODY,
        )
        self.combo.grid(row=2, column=0, sticky="ew", ipady=5)

        hint = tk.Label(
            container,
            text=(
                "可直接输入游戏内显示的关卡名称。选择“自动选择”时，"
                "由执行器按当前可用进度决定关卡；也可以把它保存为常用选项。"
            ),
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            justify="left",
            wraplength=430,
            anchor="w",
        )
        hint.grid(row=3, column=0, sticky="ew", pady=(10, 0))

        self.feedback = tk.Label(
            container,
            text="",
            bg=SURFACE,
            fg=ACCENT,
            font=FONT_SMALL,
            anchor="w",
        )
        self.feedback.grid(row=4, column=0, sticky="ew", pady=(6, 0))

        buttons = tk.Frame(container, bg=SURFACE)
        buttons.grid(row=6, column=0, sticky="ew", pady=(8, 0))
        self.make_common_button = RoundedButton(
            buttons,
            "加入常用",
            self.add_to_presets,
            kind="ghost",
            width=96,
            height=34,
            font=FONT_SMALL,
        )
        self.make_common_button.pack(side="left")
        self.cancel_button = RoundedButton(
            buttons,
            "取消",
            self.cancel,
            kind="secondary",
            width=82,
            height=34,
            font=FONT_SMALL,
        )
        self.cancel_button.pack(side="right")
        self.save_button = RoundedButton(
            buttons,
            "保存",
            self.save,
            kind="primary",
            width=92,
            height=34,
            font=FONT_SMALL_BOLD,
        )
        self.save_button.pack(side="right", padx=(0, 8))

    def _badge(self, parent: tk.Widget, text: str, size: int) -> tk.Canvas:
        canvas = tk.Canvas(
            parent, width=size, height=size, bg=SURFACE, highlightthickness=0
        )
        canvas.create_polygon(
            rounded_rect_points(1, 1, size - 1, size - 1, 11),
            smooth=True,
            splinesteps=24,
            fill=ACCENT_SOFT,
            outline=ACCENT_SOFT,
        )
        canvas.create_text(
            size / 2,
            size / 2,
            text=text,
            fill=ACCENT,
            font=(FONT_FAMILY, 11, "bold"),
        )
        return canvas

    def _center_on_parent(self, width: int, height: int) -> None:
        self.update_idletasks()
        parent = self.app
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _select_text(self) -> None:
        self.combo.focus_set()
        self.combo.selection_range(0, "end")

    def _on_return(self, _event=None) -> str:
        self.save()
        return "break"

    def add_to_presets(self) -> None:
        value = self.stage_var.get().strip()
        if not value:
            self.feedback.configure(text="请先输入关卡名称", fg=WARNING)
            return
        self.presets = self.app.add_preset(self.task.id, value)
        self.presets = list(
            dict.fromkeys([*self.presets, self.current_stage, DEFAULT_STAGE])
        )
        self.combo.configure(values=self.presets)
        self.feedback.configure(text=f"已将“{value}”加入 {self.task.label} 常用关卡", fg=SUCCESS)

    def save(self) -> None:
        value = self.stage_var.get().strip() or DEFAULT_STAGE
        self.app.apply_stage(self.task.id, value)
        self.cancel()

    def cancel(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if getattr(self.app, "stage_dialog", None) is self:
            self.app.stage_dialog = None
        self.destroy()


class TaskRow(tk.Frame):
    """One selectable task row with a custom checkbox and optional gear."""

    def __init__(
        self,
        parent: tk.Widget,
        app: "Dashboard",
        task: TaskSpec,
        variable: tk.BooleanVar,
        on_select: Callable[[str], None],
        on_settings: Callable[[str], None],
    ) -> None:
        super().__init__(parent, bg=SURFACE, cursor="hand2")
        self.app = app
        self.task = task
        self.variable = variable
        self.on_select = on_select
        self.on_settings = on_settings
        self.selected = False
        self._destroying = False
        self._trace_id = self.variable.trace_add("write", self._on_variable)

        self.indicator = tk.Frame(self, bg=SURFACE, width=3)
        self.indicator.pack(side="left", fill="y")
        self.checkbox = CheckBox(
            self, self.variable, background=SURFACE, size=22
        )
        self.checkbox.pack(side="left", padx=(10, 10), pady=9)

        self.text_frame = tk.Frame(self, bg=SURFACE)
        self.text_frame.pack(side="left", fill="x", expand=True)
        self.title_label = tk.Label(
            self.text_frame,
            text=f"{task.number}. {task.label}",
            bg=SURFACE,
            fg=TEXT,
            font=(FONT_FAMILY, 10, "bold"),
            anchor="w",
        )
        self.title_label.pack(anchor="w")
        self.subtitle_label = tk.Label(
            self.text_frame,
            text="",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_TINY,
            anchor="w",
        )
        self.subtitle_label.pack(anchor="w", pady=(2, 0))

        self.gear: tk.Label | None = None
        self.badge: tk.Label | None = None
        if task.has_stage:
            self.gear = tk.Label(
                self,
                text="⚙",
                bg=SURFACE,
                fg=MUTED,
                font=("Segoe UI Symbol", 14),
                cursor="hand2",
                padx=4,
                pady=2,
            )
            self.gear.pack(side="right", padx=(8, 8))
            Tooltip(
                self.gear,
                (
                    "设置“首领剿灭”的关卡和扫荡选项"
                    if task.id == "boss_raid"
                    else "设置“战术模拟”的芯片和自动演算选项"
                    if task.id == "tactical_sim"
                    else "设置“前线试炼”的类别、关卡和扫荡选项"
                    if task.id == "frontline_trial"
                    else "设置“记忆风暴”的模式和扫荡选项"
                    if task.id == "memory_storm"
                    else "设置“背包制作”的分类和目标背包"
                    if task.id == "backpack"
                    else f"设置“{task.label}”关卡"
                ),
            )
            self.gear.bind("<Button-1>", self._open_settings)
            self.gear.bind("<Enter>", lambda _e: self.gear.configure(fg=ACCENT))
            self.gear.bind("<Leave>", lambda _e: self.gear.configure(fg=self._gear_color()))
        else:
            self.badge = tk.Label(
                self,
                text="自动登录",
                bg=SURFACE,
                fg=SUCCESS,
                font=FONT_TINY,
                padx=4,
                pady=3,
            )
            self.badge.pack(side="right", padx=(8, 9))

        for widget in (self, self.text_frame, self.title_label, self.subtitle_label):
            widget.bind("<Button-1>", self._select)

        self.refresh()

    def _select(self, _event=None) -> None:
        self.on_select(self.task.id)

    def _open_settings(self, _event=None) -> str:
        self.on_settings(self.task.id)
        return "break"

    def _on_variable(self, *_args) -> None:
        if self._destroying:
            return
        self.app.on_task_toggled(self.task.id, bool(self.variable.get()))

    def _gear_color(self) -> str:
        return ACCENT if self.selected else MUTED

    def set_selected(self, selected: bool) -> None:
        if selected == self.selected:
            return
        self.selected = bool(selected)
        self.refresh()

    def refresh(self) -> None:
        background = ACCENT_SOFT if self.selected else SURFACE
        self.configure(bg=background)
        self.text_frame.configure(bg=background)
        self.title_label.configure(
            bg=background, fg=TEXT, font=(FONT_FAMILY, 10, "bold")
        )
        self.subtitle_label.configure(bg=background, fg=MUTED)
        self.checkbox.set_background(background)
        self.indicator.configure(bg=ACCENT if self.selected else background)
        if self.gear is not None:
            self.gear.configure(bg=background, fg=self._gear_color())
        if self.badge is not None:
            self.badge.configure(bg=background)
        self.subtitle_label.configure(text=self._subtitle())

    def _subtitle(self) -> str:
        if not self.task.has_stage:
            return self.task.short_description
        if self.task.id == "boss_raid":
            stage = self.app.state.stages.get("boss_raid", BOSS_CROSSROAD_STAGE)
            count = int(self.app.state.boss_raid.get("count", 1))
            record = self.app.state.boss_raid.get("battle_record", "01")
            return _truncate(f"{stage} · {count}次 · 记录{record}", 24)
        if self.task.id == "tactical_sim":
            return self.app._tactical_row_subtitle()
        if self.task.id == "frontline_trial":
            return self.app._frontline_row_subtitle()
        if self.task.id == "memory_storm":
            return self.app._memory_row_subtitle()
        if self.task.id == "backpack":
            return self.app._backpack_row_subtitle()
        stage = self.app.state.stages.get(self.task.id, DEFAULT_STAGE)
        return f"关卡：{_truncate(stage, 24)}"

    def destroy(self) -> None:
        self._destroying = True
        try:
            self.variable.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass
        super().destroy()


class Dashboard(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.project_root = PROJECT_ROOT
        self.state = GuiState(STATE_PATH)
        self.resolution_var = tk.StringVar(
            value=RESOLUTION_LABELS[self.state.resolution]
        )
        self.resolution_enabled_var = tk.BooleanVar(
            value=self.state.resolution_enabled
        )
        self.resolution_summary_var = tk.StringVar()
        self.resolution_combo: ttk.Combobox | None = None
        self._update_resolution_summary()
        self.config = self._read_config()
        self.log_file = LOG_PATH
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir = self.log_file.parent

        self.variables: dict[str, tk.BooleanVar] = {
            task.id: tk.BooleanVar(value=self.state.enabled.get(task.id, False))
            for task in TASK_LIST
        }
        self.rows: dict[str, TaskRow] = {}
        self.detail_frames: dict[str, tk.Frame] = {}
        self.detail_stage_labels: dict[str, tk.Label] = {}
        self.detail_stage_buttons: dict[str, RoundedButton] = {}
        self.detail_status_labels: dict[str, tk.Label] = {}
        self.stage_page_labels: dict[str, tk.Label] = {}
        self.stage_page_buttons: dict[str, RoundedButton] = {}
        self.pages: dict[str, tk.Frame] = {}
        self.tab_widgets: dict[str, tuple[tk.Frame, tk.Label, tk.Frame]] = {}
        self.stage_dialog: StageDialog | None = None
        self.boss_dialog: BossSettingsDialog | None = None
        self.boss_detail_stage_label: tk.Label | None = None
        self.boss_detail_options_label: tk.Label | None = None
        self.tactical_dialog: TacticalSettingsDialog | None = None
        self.tactical_detail_chip_label: tk.Label | None = None
        self.tactical_detail_options_label: tk.Label | None = None
        self.frontline_dialog: FrontlineSettingsDialog | None = None
        self.frontline_detail_stage_label: tk.Label | None = None
        self.frontline_detail_options_label: tk.Label | None = None
        self.memory_dialog: MemorySettingsDialog | None = None
        self.memory_detail_mode_label: tk.Label | None = None
        self.memory_detail_options_label: tk.Label | None = None
        self.backpack_dialog: BackpackSettingsDialog | None = None
        self.backpack_detail_target_label: tk.Label | None = None
        self.backpack_detail_options_label: tk.Label | None = None

        self.process: subprocess.Popen[str] | None = None
        self._worker: threading.Thread | None = None
        self._output_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._stop_requested = False
        self._bulk_update = False
        self._current_page = "run"

        self._setup_window()
        self._setup_style()
        self._build_topbar()
        self._build_pages()
        self.select_task(self.state.selected_task, save=False)
        self._refresh_boss_ui()
        self._refresh_tactical_ui()
        self._refresh_frontline_ui()
        self._refresh_memory_ui()
        self._refresh_backpack_ui()
        self._refresh_state_ui(initial=True)
        self.show_page("run")
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._poll_output)
        self._log(
            "界面已启动。勾选任务，点击齿轮设置关卡/玩法选项，然后按“开始执行”。"
        )

    # -- setup -------------------------------------------------------------

    def _read_config(self) -> dict[str, Any]:
        try:
            return json.loads((PROJECT_ROOT / "config.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _setup_window(self) -> None:
        self.title(WINDOW_TITLE)
        self.configure(bg=PAGE_BG)
        self.icon_photo: tk.PhotoImage | None = None
        try:
            self.icon_photo = tk.PhotoImage(file=str(PROJECT_ROOT / "assets" / "app-icon.png"))
            self.iconphoto(True, self.icon_photo)
        except tk.TclError:
            self.icon_photo = None
        self.minsize(1080, 720)
        geometry = self.state.window_geometry.strip()
        if geometry:
            self.geometry(geometry)
        else:
            width, height = 1160, 790
            x = max(0, (self.winfo_screenwidth() - width) // 2)
            y = max(0, (self.winfo_screenheight() - height) // 2 - 24)
            self.geometry(f"{width}x{height}+{x}+{y}")

    def _setup_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Stage.TCombobox",
            fieldbackground="#FFFFFF",
            background="#FFFFFF",
            foreground=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            arrowcolor=MUTED,
            padding=8,
        )
        style.map(
            "Stage.TCombobox",
            fieldbackground=[("readonly", "#FFFFFF")],
            selectbackground=[("readonly", ACCENT_SOFT)],
            selectforeground=[("readonly", TEXT)],
            bordercolor=[("focus", ACCENT)],
        )

    # -- common UI pieces --------------------------------------------------

    def _card(self, parent: tk.Widget) -> tuple[tk.Frame, tk.Frame]:
        outer = tk.Frame(
            parent,
            bg=SURFACE,
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
        )
        inner = tk.Frame(outer, bg=SURFACE)
        inner.pack(fill="both", expand=True, padx=16, pady=14)
        return outer, inner

    def _section_separator(self, parent: tk.Widget, pady: tuple[int, int] = (10, 10)) -> None:
        tk.Frame(parent, bg=BORDER, height=1).pack(fill="x", pady=pady)

    def _badge(
        self,
        parent: tk.Widget,
        text: str,
        size: int = 38,
        *,
        background: str = SURFACE,
        fill: str = ACCENT_SOFT,
        foreground: str = ACCENT,
    ) -> tk.Canvas:
        canvas = tk.Canvas(
            parent,
            width=size,
            height=size,
            bg=background,
            highlightthickness=0,
            bd=0,
        )
        canvas.create_polygon(
            rounded_rect_points(1, 1, size - 1, size - 1, 10),
            smooth=True,
            splinesteps=24,
            fill=fill,
            outline=fill,
        )
        canvas.create_text(
            size / 2,
            size / 2,
            text=text,
            fill=foreground,
            font=(FONT_FAMILY, max(9, size // 4), "bold"),
        )
        return canvas

    def _build_topbar(self) -> None:
        topbar = tk.Frame(self, bg=SURFACE)
        topbar.pack(side="top", fill="x")
        tk.Frame(topbar, bg=BORDER, height=1).pack(side="bottom", fill="x")

        brand = tk.Frame(topbar, bg=SURFACE)
        brand.pack(side="left", padx=(22, 16), pady=10)
        logo = tk.Canvas(
            brand, width=38, height=38, bg=SURFACE, highlightthickness=0, bd=0
        )
        logo.pack(side="left")
        self.brand_logo_photo = tk.PhotoImage(
            file=str(PROJECT_ROOT / "assets" / "brand-logo.png")
        )
        logo.create_image(19, 19, image=self.brand_logo_photo)
        brand_text = tk.Frame(brand, bg=SURFACE)
        brand_text.pack(side="left", padx=(10, 0))
        tk.Label(
            brand_text,
            text=BRAND_NAME,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BRAND,
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            brand_text,
            text=BRAND_SUBTITLE,
            bg=SURFACE,
            fg=SUBTLE,
            font=(FONT_FAMILY, 7),
            anchor="w",
        ).pack(anchor="w", pady=(1, 0))

        self.tab_bar = tk.Frame(topbar, bg=SURFACE)
        self.tab_bar.pack(side="left", fill="y", padx=(18, 0))
        for key, label in PAGES:
            tab = tk.Frame(self.tab_bar, bg=SURFACE, cursor="hand2")
            tab.pack(side="left", fill="y", padx=(0, 3))
            label_widget = tk.Label(
                tab,
                text=label,
                bg=SURFACE,
                fg=MUTED,
                font=(FONT_FAMILY, 10, "bold"),
                padx=14,
                cursor="hand2",
            )
            label_widget.pack(side="top", fill="both", expand=True, pady=(15, 12))
            underline = tk.Frame(tab, bg=SURFACE, height=3)
            underline.pack(side="bottom", fill="x")
            label_widget.bind("<Button-1>", lambda _e, k=key: self.show_page(k))
            tab.bind("<Button-1>", lambda _e, k=key: self.show_page(k))
            label_widget.bind(
                "<Enter>", lambda _e, k=key: self._hover_tab(k, True)
            )
            label_widget.bind(
                "<Leave>", lambda _e, k=key: self._hover_tab(k, False)
            )
            self.tab_widgets[key] = (tab, label_widget, underline)

        self.top_status = tk.Label(
            topbar,
            text="● 就绪",
            bg=SURFACE,
            fg=SUCCESS,
            font=FONT_SMALL,
            anchor="e",
        )
        self.top_status.pack(side="right", padx=(8, 22), pady=16)

    def _hover_tab(self, key: str, hover: bool) -> None:
        if key == self._current_page:
            return
        _tab, label, _underline = self.tab_widgets[key]
        label.configure(fg=TEXT if hover else MUTED)

    def _build_pages(self) -> None:
        self.content = tk.Frame(self, bg=PAGE_BG)
        self.content.pack(side="top", fill="both", expand=True)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.pack_propagate(False)

        builders = {
            "run": self._build_run_page,
            "stages": self._build_stage_page,
            "logs": self._build_log_page,
            "settings": self._build_settings_page,
        }
        for key, _label in PAGES:
            page = tk.Frame(self.content, bg=PAGE_BG)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = page
            builders[key](page)

    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        self._current_page = key
        self.pages[key].tkraise()
        for tab_key, (_tab, label, underline) in self.tab_widgets.items():
            active = tab_key == key
            label.configure(fg=ACCENT if active else MUTED)
            underline.configure(bg=ACCENT if active else SURFACE)

    # -- page 1: run -------------------------------------------------------

    def _build_run_page(self, page: tk.Frame) -> None:
        inner = tk.Frame(page, bg=PAGE_BG)
        inner.pack(fill="both", expand=True, padx=20, pady=(18, 16))
        inner.grid_rowconfigure(0, weight=1)
        inner.grid_columnconfigure(0, weight=0, minsize=390)
        inner.grid_columnconfigure(1, weight=1)

        self._build_task_list_card(inner)
        self._build_detail_card(inner)
        self._build_action_bar(inner)

    def _build_task_list_card(self, parent: tk.Frame) -> None:
        outer, inner = self._card(parent)
        outer.grid(row=0, column=0, sticky="nsew", padx=(0, 14))

        header = tk.Frame(inner, bg=SURFACE)
        header.pack(fill="x")
        tk.Label(
            header,
            text="执行任务",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(side="left")
        self.left_count_label = tk.Label(
            header,
            text="已选 0 / 6",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="e",
        )
        self.left_count_label.pack(side="right")

        tk.Label(
            inner,
            text="勾选需要执行的项目；点击齿轮设置关卡或玩法选项。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(fill="x", pady=(4, 10))
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x")

        bottom = tk.Frame(inner, bg=SURFACE)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        RoundedButton(
            bottom,
            "全选",
            self.select_all,
            kind="secondary",
            width=76,
            height=30,
            font=FONT_SMALL,
        ).pack(side="left")
        RoundedButton(
            bottom,
            "清空",
            self.clear_all,
            kind="secondary",
            width=76,
            height=30,
            font=FONT_SMALL,
        ).pack(side="left", padx=(8, 0))

        tk.Frame(inner, bg=BORDER, height=1).pack(side="bottom", fill="x", pady=(10, 0))

        self.task_rows_container = tk.Frame(inner, bg=SURFACE)
        self.task_rows_container.pack(fill="x", pady=(6, 0))
        for task in TASK_LIST:
            row = TaskRow(
                self.task_rows_container,
                self,
                task,
                self.variables[task.id],
                self.select_task,
                self.open_stage_dialog,
            )
            row.pack(fill="x", pady=1)
            self.rows[task.id] = row

    def _build_detail_card(self, parent: tk.Frame) -> None:
        outer, inner = self._card(parent)
        outer.grid(row=0, column=1, sticky="nsew")

        header = tk.Frame(inner, bg=SURFACE)
        header.pack(fill="x")
        tk.Label(
            header,
            text="任务详情",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="按任务编号顺序执行",
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_SMALL,
            anchor="e",
        ).pack(side="right")
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=(10, 0))

        self.detail_container = tk.Frame(inner, bg=SURFACE)
        self.detail_container.pack(fill="both", expand=True, pady=(4, 0))
        self.detail_container.grid_rowconfigure(0, weight=1)
        self.detail_container.grid_columnconfigure(0, weight=1)

        for task in TASK_LIST:
            frame = self._build_detail(task, self.detail_container)
            frame.grid(row=0, column=0, sticky="nsew")
            self.detail_frames[task.id] = frame

    def _build_detail(self, task: TaskSpec, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=SURFACE)
        top = tk.Frame(frame, bg=SURFACE)
        top.pack(fill="x", pady=(12, 0))
        self._badge(
            top,
            f"{task.number:02d}",
            40,
            background=SURFACE,
            fill=ACCENT_SOFT,
            foreground=ACCENT,
        ).pack(side="left")
        title_box = tk.Frame(top, bg=SURFACE)
        title_box.pack(side="left", padx=(12, 0))
        tk.Label(
            title_box,
            text=task.label,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_TITLE,
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text=task.short_description,
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        status = tk.Label(
            top,
            text="已勾选",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_TINY,
            padx=9,
            pady=4,
        )
        status.pack(side="right", pady=(4, 0))
        self.detail_status_labels[task.id] = status

        tk.Label(
            frame,
            text=task.description,
            bg=SURFACE,
            fg="#4B5563",
            font=FONT_BODY,
            anchor="w",
            justify="left",
            wraplength=600,
        ).pack(fill="x", pady=(12, 0))

        if task.id != "start_game":
            resolution_row = tk.Frame(frame, bg=SURFACE)
            resolution_row.pack(fill="x", pady=(8, 0))
            tk.Label(
                resolution_row,
                text="全局分辨率：",
                bg=SURFACE,
                fg=SUBTLE,
                font=FONT_SMALL,
                anchor="w",
            ).pack(side="left")
            tk.Label(
                resolution_row,
                textvariable=self.resolution_summary_var,
                bg=SURFACE,
                fg=TEXT,
                font=FONT_SMALL_BOLD,
                anchor="w",
            ).pack(side="left")

        tk.Frame(frame, bg=BORDER, height=1).pack(fill="x", pady=(14, 14))

        if task.id == "start_game":
            self._build_start_detail(frame)
        elif task.id == "boss_raid":
            self._build_boss_detail(frame, task)
        elif task.id == "tactical_sim":
            self._build_tactical_detail(frame, task)
        elif task.id == "frontline_trial":
            self._build_frontline_detail(frame, task)
        elif task.id == "memory_storm":
            self._build_memory_detail(frame, task)
        elif task.id == "backpack":
            self._build_backpack_detail(frame, task)
        else:
            self._build_stage_detail(frame, task)
        return frame

    def _build_start_detail(self, frame: tk.Frame) -> None:
        tk.Label(
            frame,
            text="自动登录流程",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")

        process_card = tk.Frame(
            frame,
            bg="#F7FAFE",
            highlightbackground="#E3ECFB",
            highlightthickness=1,
            bd=0,
        )
        process_card.pack(fill="x", pady=(10, 0), ipady=12)
        steps = [
            ("01", "启动客户端"),
            ("02", "识别标题"),
            ("03", "关闭公告"),
            ("04", "进入游戏"),
            ("05", "主界面"),
        ]
        step_row = tk.Frame(process_card, bg="#F7FAFE")
        step_row.pack(fill="x", padx=12)
        for index, (number, label) in enumerate(steps):
            cell = tk.Frame(step_row, bg="#F7FAFE")
            cell.pack(side="left", expand=True, fill="x")
            tk.Label(
                cell,
                text=number,
                bg="#F7FAFE",
                fg=ACCENT,
                font=(FONT_FAMILY, 8, "bold"),
            ).pack()
            tk.Label(
                cell,
                text=label,
                bg="#F7FAFE",
                fg=TEXT,
                font=FONT_TINY,
            ).pack(pady=(2, 0))
            if index < len(steps) - 1:
                tk.Label(
                    step_row,
                    text="›",
                    bg="#F7FAFE",
                    fg="#AAB6C8",
                    font=(FONT_FAMILY, 16),
                ).pack(side="left", padx=0)

        tk.Label(
            frame,
            text="标题界面会优先关闭公告，再点击“进入游戏”；到达主界面后自动停止。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=600,
        ).pack(fill="x", pady=(12, 0))

        launch_mode = str(self.config.get("launch", {}).get("mode", "direct"))
        launch_text = "直接启动客户端" if launch_mode == "direct" else "通过官方启动器"
        info_bar = tk.Frame(
            frame,
            bg=SUCCESS_SOFT,
            highlightbackground="#CFEAD8",
            highlightthickness=1,
            bd=0,
        )
        info_bar.pack(fill="x", pady=(18, 0), ipady=10)
        tk.Label(
            info_bar,
            text="●",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=(FONT_FAMILY, 8),
        ).pack(side="left", padx=(12, 6))
        tk.Label(
            info_bar,
            text=f"已接入 · {launch_text} · 本机记住的账号会话",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_SMALL,
            anchor="w",
        ).pack(side="left")

        resolution_card = tk.Frame(
            frame,
            bg="#F7FAFE",
            highlightbackground="#E3ECFB",
            highlightthickness=1,
            bd=0,
        )
        resolution_card.pack(fill="x", pady=(12, 0), ipady=10)
        tk.Label(
            resolution_card,
            text="分辨率",
            bg="#F7FAFE",
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", padx=12)
        control_row = tk.Frame(resolution_card, bg="#F7FAFE")
        control_row.pack(fill="x", padx=12, pady=(6, 0))
        CheckBox(
            control_row,
            self.resolution_enabled_var,
            command=self._on_resolution_toggle,
            background="#F7FAFE",
        ).pack(side="left")
        tk.Label(
            control_row,
            text="启用分辨率适配",
            bg="#F7FAFE",
            fg=TEXT,
            font=FONT_SMALL,
        ).pack(side="left", padx=(4, 12))
        self.resolution_combo = ttk.Combobox(
            control_row,
            textvariable=self.resolution_var,
            values=[RESOLUTION_LABELS[key] for key in RESOLUTION_KEYS],
            state="readonly",
            style="Stage.TCombobox",
            width=28,
            font=FONT_SMALL,
        )
        self.resolution_combo.pack(side="right")
        self.resolution_combo.bind(
            "<<ComboboxSelected>>", self._on_resolution_selected
        )
        tk.Label(
            resolution_card,
            text=(
                "由所有任务共用：进入游戏客户端后先把窗口客户区调整到所选尺寸，"
                "再执行登录和后续任务。关闭时使用 2560×1351 基准，不调整窗口。"
            ),
            bg="#F7FAFE",
            fg=MUTED,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=600,
        ).pack(fill="x", padx=12, pady=(6, 0))

    def _resolution_summary_text(self) -> str:
        if not self.state.resolution_enabled:
            return "已关闭（使用 2560×1351 基准）"
        return RESOLUTION_LABELS.get(
            self.state.resolution,
            RESOLUTION_LABELS["2560x1351"],
        )

    def _update_resolution_summary(self) -> None:
        self.resolution_summary_var.set(self._resolution_summary_text())

    def _on_resolution_toggle(self) -> None:
        self.state.resolution_enabled = bool(
            self.resolution_enabled_var.get()
        )
        self.state.save()
        self._update_resolution_summary()
        self._log(
            "分辨率适配："
            + ("已启用" if self.state.resolution_enabled else "已关闭")
        )

    def _on_resolution_selected(self, _event: Any = None) -> None:
        selected = self.resolution_var.get()
        key = next(
            (
                candidate
                for candidate in RESOLUTION_KEYS
                if RESOLUTION_LABELS[candidate] == selected
            ),
            "2560x1351",
        )
        self.state.resolution = key
        self.state.save()
        self._update_resolution_summary()
        self._log(f"分辨率已选择：{key}")

    def _build_stage_detail(self, frame: tk.Frame, task: TaskSpec) -> None:
        tk.Label(
            frame,
            text="关卡设置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")

        stage_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        stage_card.pack(fill="x", pady=(10, 0))
        stage_inner = tk.Frame(stage_card, bg="#F8FAFD")
        stage_inner.pack(fill="x", padx=12, pady=12)
        left = tk.Frame(stage_inner, bg="#F8FAFD")
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text="当前关卡",
            bg="#F8FAFD",
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x")
        stage_label = tk.Label(
            left,
            text=self.state.stages.get(task.id, DEFAULT_STAGE),
            bg="#F8FAFD",
            fg=TEXT,
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=390,
        )
        stage_label.pack(fill="x", pady=(3, 0))
        self.detail_stage_labels[task.id] = stage_label
        button = RoundedButton(
            stage_inner,
            "设置关卡",
            lambda task_id=task.id: self.open_stage_dialog(task_id),
            kind="secondary",
            width=98,
            height=34,
            font=FONT_SMALL_BOLD,
            tooltip=f"设置“{task.label}”关卡",
        )
        button.pack(side="right", padx=(10, 0))
        self.detail_stage_buttons[task.id] = button

        tk.Label(
            frame,
            text=(
                "选择“自动选择”时由执行器决定关卡；也可点击“设置关卡”输入"
                "游戏内显示的关卡名并保存为常用选项。"
            ),
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=600,
        ).pack(fill="x", pady=(10, 0))

        notice = tk.Frame(
            frame,
            bg=WARNING_SOFT,
            highlightbackground=WARNING_BORDER,
            highlightthickness=1,
            bd=0,
        )
        notice.pack(fill="x", pady=(18, 0), ipady=10)
        tk.Label(
            notice,
            text="自动执行流程待接入",
            bg=WARNING_SOFT,
            fg=WARNING,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", padx=12)
        tk.Label(
            notice,
            text="当前版本会保存关卡配置并写入任务队列；游戏内进入关卡、自动战斗和领奖步骤尚未启用。",
            bg=WARNING_SOFT,
            fg=WARNING,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=580,
        ).pack(fill="x", padx=12, pady=(3, 0))

    def _build_boss_detail(self, frame: tk.Frame, task: TaskSpec) -> None:
        tk.Label(
            frame,
            text="扫荡设置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")

        stage_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        stage_card.pack(fill="x", pady=(10, 0))
        stage_inner = tk.Frame(stage_card, bg="#F8FAFD")
        stage_inner.pack(fill="x", padx=12, pady=12)
        left = tk.Frame(stage_inner, bg="#F8FAFD")
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text="当前关卡",
            bg="#F8FAFD",
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x")
        self.boss_detail_stage_label = tk.Label(
            left,
            text=self.state.stages.get(task.id, BOSS_CROSSROAD_STAGE),
            bg="#F8FAFD",
            fg=TEXT,
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=390,
        )
        self.boss_detail_stage_label.pack(fill="x", pady=(3, 0))
        RoundedButton(
            stage_inner,
            "扫荡设置",
            lambda task_id=task.id: self.open_stage_dialog(task_id),
            kind="secondary",
            width=98,
            height=34,
            font=FONT_SMALL_BOLD,
            tooltip="设置首领剿灭的关卡、次数和扫荡选项",
        ).pack(side="right", padx=(10, 0))

        options_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        options_card.pack(fill="x", pady=(10, 0))
        self.boss_detail_options_label = tk.Label(
            options_card,
            text=self._boss_detail_options_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=590,
            padx=12,
            pady=10,
        )
        self.boss_detail_options_label.pack(fill="x")

        notice = tk.Frame(
            frame,
            bg=SUCCESS_SOFT,
            highlightbackground="#CFEAD8",
            highlightthickness=1,
            bd=0,
        )
        notice.pack(fill="x", pady=(18, 0), ipady=10)
        tk.Label(
            notice,
            text="已接入扫荡执行器",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", padx=12)
        tk.Label(
            notice,
            text="只执行扫荡，不点击战斗；次数用尽和体力不足时按上方设置处理。",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=580,
        ).pack(fill="x", padx=12, pady=(3, 0))

    def _build_tactical_detail(self, frame: tk.Frame, task: TaskSpec) -> None:
        tk.Label(
            frame,
            text="自动演算设置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")

        chip_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        chip_card.pack(fill="x", pady=(10, 0))
        chip_inner = tk.Frame(chip_card, bg="#F8FAFD")
        chip_inner.pack(fill="x", padx=12, pady=12)
        left = tk.Frame(chip_inner, bg="#F8FAFD")
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text="当前芯片",
            bg="#F8FAFD",
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x")
        self.tactical_detail_chip_label = tk.Label(
            left,
            text=self._tactical_chip_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=390,
        )
        self.tactical_detail_chip_label.pack(fill="x", pady=(3, 0))
        RoundedButton(
            chip_inner,
            "演算设置",
            lambda task_id=task.id: self.open_stage_dialog(task_id),
            kind="secondary",
            width=98,
            height=34,
            font=FONT_SMALL_BOLD,
            tooltip="设置战术模拟的芯片类型、颜色和自动演算选项",
        ).pack(side="right", padx=(10, 0))

        options_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        options_card.pack(fill="x", pady=(10, 0))
        self.tactical_detail_options_label = tk.Label(
            options_card,
            text=self._tactical_detail_options_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=590,
            padx=12,
            pady=10,
        )
        self.tactical_detail_options_label.pack(fill="x")

        notice = tk.Frame(
            frame,
            bg=SUCCESS_SOFT,
            highlightbackground="#CFEAD8",
            highlightthickness=1,
            bd=0,
        )
        notice.pack(fill="x", pady=(18, 0), ipady=10)
        tk.Label(
            notice,
            text="已接入自动演算执行器",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", padx=12)
        tk.Label(
            notice,
            text="只执行自动演算，不进入关卡战斗；次数券和体力药按上方设置处理。",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=580,
        ).pack(fill="x", padx=12, pady=(3, 0))

    def _build_frontline_detail(self, frame: tk.Frame, task: TaskSpec) -> None:
        tk.Label(
            frame,
            text="扫荡设置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")

        stage_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        stage_card.pack(fill="x", pady=(10, 0))
        stage_inner = tk.Frame(stage_card, bg="#F8FAFD")
        stage_inner.pack(fill="x", padx=12, pady=12)
        left = tk.Frame(stage_inner, bg="#F8FAFD")
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text="当前类别 / 关卡",
            bg="#F8FAFD",
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x")
        self.frontline_detail_stage_label = tk.Label(
            left,
            text=self._frontline_stage_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=390,
        )
        self.frontline_detail_stage_label.pack(fill="x", pady=(3, 0))
        RoundedButton(
            stage_inner,
            "试炼设置",
            lambda task_id=task.id: self.open_stage_dialog(task_id),
            kind="secondary",
            width=98,
            height=34,
            font=FONT_SMALL_BOLD,
            tooltip="设置前线试炼的类别、关卡、扫荡内容和选项",
        ).pack(side="right", padx=(10, 0))

        options_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        options_card.pack(fill="x", pady=(10, 0))
        self.frontline_detail_options_label = tk.Label(
            options_card,
            text=self._frontline_detail_options_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=590,
            padx=12,
            pady=10,
        )
        self.frontline_detail_options_label.pack(fill="x")

        notice = tk.Frame(
            frame,
            bg=SUCCESS_SOFT,
            highlightbackground="#CFEAD8",
            highlightthickness=1,
            bd=0,
        )
        notice.pack(fill="x", pady=(18, 0), ipady=10)
        tk.Label(
            notice,
            text="已接入扫荡执行器",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", padx=12)
        tk.Label(
            notice,
            text="只执行扫荡，不进入关卡战斗；次数券和体力药按上方设置处理。",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=580,
        ).pack(fill="x", padx=12, pady=(3, 0))

    def _build_memory_detail(self, frame: tk.Frame, task: TaskSpec) -> None:
        tk.Label(
            frame,
            text="扫荡设置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")

        mode_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        mode_card.pack(fill="x", pady=(10, 0))
        mode_inner = tk.Frame(mode_card, bg="#F8FAFD")
        mode_inner.pack(fill="x", padx=12, pady=12)
        left = tk.Frame(mode_inner, bg="#F8FAFD")
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text="当前模式（只选最外层）",
            bg="#F8FAFD",
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x")
        self.memory_detail_mode_label = tk.Label(
            left,
            text=self._memory_mode_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=390,
        )
        self.memory_detail_mode_label.pack(fill="x", pady=(3, 0))
        RoundedButton(
            mode_inner,
            "记忆设置",
            lambda task_id=task.id: self.open_stage_dialog(task_id),
            kind="secondary",
            width=98,
            height=34,
            font=FONT_SMALL_BOLD,
            tooltip="设置记忆风暴的模式、次数和体力药",
        ).pack(side="right", padx=(10, 0))

        options_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        options_card.pack(fill="x", pady=(10, 0))
        self.memory_detail_options_label = tk.Label(
            options_card,
            text=self._memory_detail_options_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=590,
            padx=12,
            pady=10,
        )
        self.memory_detail_options_label.pack(fill="x")

        notice = tk.Frame(
            frame,
            bg=SUCCESS_SOFT,
            highlightbackground="#CFEAD8",
            highlightthickness=1,
            bd=0,
        )
        notice.pack(fill="x", pady=(18, 0), ipady=10)
        tk.Label(
            notice,
            text="已接入扫荡执行器",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", padx=12)
        tk.Label(
            notice,
            text="只执行扫荡，不进入战斗；模式只点最外层，且不会使用纯晶兑换。",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=580,
        ).pack(fill="x", padx=12, pady=(3, 0))

    def _build_backpack_detail(self, frame: tk.Frame, task: TaskSpec) -> None:
        tk.Label(
            frame,
            text="背包选择",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")

        target_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        target_card.pack(fill="x", pady=(10, 0))
        target_inner = tk.Frame(target_card, bg="#F8FAFD")
        target_inner.pack(fill="x", padx=12, pady=12)
        left = tk.Frame(target_inner, bg="#F8FAFD")
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text="当前目标（游戏左侧列表名字）",
            bg="#F8FAFD",
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(fill="x")
        self.backpack_detail_target_label = tk.Label(
            left,
            text=self._backpack_target_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=(FONT_FAMILY, 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=420,
        )
        self.backpack_detail_target_label.pack(fill="x", pady=(3, 0))
        RoundedButton(
            target_inner,
            "背包设置",
            lambda task_id=task.id: self.open_stage_dialog(task_id),
            kind="secondary",
            width=98,
            height=34,
            font=FONT_SMALL_BOLD,
            tooltip="选择背包分类和目标背包",
        ).pack(side="right", padx=(10, 0))

        options_card = tk.Frame(
            frame,
            bg="#F8FAFD",
            highlightbackground="#E7EDF6",
            highlightthickness=1,
            bd=0,
        )
        options_card.pack(fill="x", pady=(10, 0))
        self.backpack_detail_options_label = tk.Label(
            options_card,
            text=self._backpack_detail_options_text(),
            bg="#F8FAFD",
            fg=TEXT,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=590,
            padx=12,
            pady=10,
        )
        self.backpack_detail_options_label.pack(fill="x")

        notice = tk.Frame(
            frame,
            bg=SUCCESS_SOFT,
            highlightbackground="#CFEAD8",
            highlightthickness=1,
            bd=0,
        )
        notice.pack(fill="x", pady=(18, 0), ipady=10)
        tk.Label(
            notice,
            text="随机A级背包已接入自动制作",
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(fill="x", padx=12)
        tk.Label(
            notice,
            text=(
                "目标为随机A级背包且勾选“实际制作”时，脚本读取材料剩余数量，"
                "自动填满 4 格并点击“制作”，处理“获得道具”界面；"
                "其他背包仍只打开详情校验。"
            ),
            bg=SUCCESS_SOFT,
            fg=SUCCESS,
            font=FONT_TINY,
            anchor="w",
            justify="left",
            wraplength=580,
        ).pack(fill="x", padx=12, pady=(3, 0))

    def _build_action_bar(self, parent: tk.Frame) -> None:
        bar = tk.Frame(
            parent,
            bg=SURFACE,
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
        )
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        inner = tk.Frame(bar, bg=SURFACE)
        inner.pack(fill="x", padx=16, pady=11)

        summary_box = tk.Frame(inner, bg=SURFACE)
        summary_box.pack(side="left", fill="x", expand=True)
        tk.Label(
            summary_box,
            text="本次执行",
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_TINY,
            anchor="w",
        ).pack(anchor="w")
        self.action_summary = tk.Label(
            summary_box,
            text="尚未选择任务",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
            justify="left",
            wraplength=720,
        )
        self.action_summary.pack(anchor="w", pady=(2, 0))

        self.start_button = RoundedButton(
            inner,
            "开始执行",
            self.start_execution,
            kind="primary",
            width=150,
            height=42,
            font=(FONT_FAMILY, 10, "bold"),
        )
        self.start_button.pack(side="right")
        self.stop_button = RoundedButton(
            inner,
            "停止",
            self.stop_execution,
            kind="secondary",
            width=80,
            height=42,
            font=FONT_SMALL,
        )
        self.stop_button.pack(side="right", padx=(0, 8))
        self.stop_button.set_enabled(False)

    # -- page 2: stage settings -------------------------------------------

    def _build_stage_page(self, page: tk.Frame) -> None:
        inner = tk.Frame(page, bg=PAGE_BG)
        inner.pack(fill="both", expand=True, padx=20, pady=(18, 16))
        outer, card = self._card(inner)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(card, bg=SURFACE)
        header.pack(fill="x")
        tk.Label(
            header,
            text="关卡配置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(side="left")
        tk.Label(
            header,
            text="集中设置首领剿灭、战术模拟、前线试炼、记忆风暴和背包制作的配置",
            bg=SURFACE,
            fg=SUBTLE,
            font=FONT_SMALL,
            anchor="e",
        ).pack(side="right")
        tk.Label(
            card,
            text=(
                "首领剿灭、战术模拟、前线试炼和记忆风暴使用各自的专用设置窗口"
                "（关卡/芯片/关卡类别、扫荡内容、模式、次数、次数券、体力药）；"
                "背包制作使用独立的分类/目标设置窗口（随机A可自动选材制作）；"
                "所有配置保存在 gui_state.json。"
            ),
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
            justify="left",
            wraplength=1000,
        ).pack(fill="x", pady=(4, 0))
        self._section_separator(card, (14, 4))

        for index, task in enumerate(STAGE_TASKS):
            row = tk.Frame(card, bg=SURFACE)
            row.pack(fill="x", pady=(10, 10))
            left = tk.Frame(row, bg=SURFACE)
            left.pack(side="left", fill="x", expand=True)
            self._badge(left, f"{task.number:02d}", 36, background=SURFACE).pack(side="left")
            text = tk.Frame(left, bg=SURFACE)
            text.pack(side="left", padx=(12, 0))
            tk.Label(
                text,
                text=task.label,
                bg=SURFACE,
                fg=TEXT,
                font=FONT_BODY_BOLD,
                anchor="w",
            ).pack(anchor="w")
            tk.Label(
                text,
                text=task.short_description,
                bg=SURFACE,
                fg=MUTED,
                font=FONT_TINY,
                anchor="w",
            ).pack(anchor="w", pady=(1, 0))

            stage_label = tk.Label(
                row,
                text=self.state.stages.get(task.id, DEFAULT_STAGE),
                bg=SURFACE,
                fg=TEXT,
                font=FONT_SMALL_BOLD,
                anchor="e",
                justify="right",
                wraplength=250,
            )
            stage_label.pack(side="right", padx=(0, 12))
            self.stage_page_labels[task.id] = stage_label
            button = RoundedButton(
                row,
                (
                    "扫荡设置"
                    if task.id == "boss_raid"
                    else "演算设置"
                    if task.id == "tactical_sim"
                    else "试炼设置"
                    if task.id == "frontline_trial"
                    else "记忆设置"
                    if task.id == "memory_storm"
                    else "背包设置"
                    if task.id == "backpack"
                    else "设置关卡"
                ),
                lambda task_id=task.id: self.open_stage_dialog(task_id),
                kind="secondary",
                width=96,
                height=33,
                font=FONT_SMALL,
            )
            button.pack(side="right", padx=(0, 6))
            self.stage_page_buttons[task.id] = button
            if index < len(STAGE_TASKS) - 1:
                tk.Frame(card, bg=BORDER, height=1).pack(fill="x")

    # -- page 3: log -------------------------------------------------------

    def _build_log_page(self, page: tk.Frame) -> None:
        inner = tk.Frame(page, bg=PAGE_BG)
        inner.pack(fill="both", expand=True, padx=20, pady=(18, 16))
        outer, card = self._card(inner)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(card, bg=SURFACE)
        header.pack(fill="x")
        tk.Label(
            header,
            text="运行日志",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(side="left")
        RoundedButton(
            header,
            "打开日志目录",
            lambda: self.open_path(self.artifacts_dir),
            kind="secondary",
            width=116,
            height=31,
            font=FONT_SMALL,
        ).pack(side="right")
        RoundedButton(
            header,
            "清空",
            self.clear_log,
            kind="secondary",
            width=66,
            height=31,
            font=FONT_SMALL,
        ).pack(side="right", padx=(0, 8))
        tk.Label(
            card,
            text="点击“开始执行”后，任务执行器的输出会实时显示在这里。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(fill="x", pady=(4, 10))

        text_frame = tk.Frame(card, bg="#0F172A", highlightthickness=0)
        text_frame.pack(fill="both", expand=True)
        self.log_text = tk.Text(
            text_frame,
            bg="#0F172A",
            fg="#D7E2F0",
            insertbackground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="word",
            font=FONT_MONO,
            padx=14,
            pady=12,
            state="disabled",
        )
        scrollbar = ttk.Scrollbar(
            text_frame, orient="vertical", command=self.log_text.yview
        )
        self.log_text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        self.log_text.tag_configure("normal", foreground="#D7E2F0")
        self.log_text.tag_configure("muted", foreground="#94A3B8")
        self.log_text.tag_configure("success", foreground="#86EFAC")
        self.log_text.tag_configure("warning", foreground="#FDE68A")
        self.log_text.tag_configure("error", foreground="#FCA5A5")

    # -- page 4: settings --------------------------------------------------

    def _build_settings_page(self, page: tk.Frame) -> None:
        inner = tk.Frame(page, bg=PAGE_BG)
        inner.pack(fill="both", expand=True, padx=20, pady=(18, 16))
        outer, card = self._card(inner)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(card, bg=SURFACE)
        header.pack(fill="x")
        tk.Label(
            header,
            text="设置",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SECTION,
            anchor="w",
        ).pack(side="left")
        RoundedButton(
            header,
            "打开项目目录",
            lambda: self.open_path(self.project_root),
            kind="secondary",
            width=116,
            height=31,
            font=FONT_SMALL,
        ).pack(side="right")
        tk.Label(
            card,
            text="界面状态自动保存；下面的路径和入口来自当前项目配置。",
            bg=SURFACE,
            fg=MUTED,
            font=FONT_SMALL,
            anchor="w",
        ).pack(fill="x", pady=(4, 0))
        self._section_separator(card, (14, 4))

        client_exe = (
            self.config.get("paths", {}).get("client_exe")
            or r"D:\Mecharashi\client\Mecharashi.exe"
        )
        self._path_row(
            card,
            "游戏客户端",
            client_exe,
            lambda: self.open_path(Path(client_exe).parent),
            "打开目录",
        )
        self._path_row(
            card,
            "任务执行入口",
            str(TASK_RUNNER_ENTRY),
            lambda: self.open_path(TASK_RUNNER_ENTRY.parent),
            "打开目录",
        )
        self._path_row(
            card,
            "自动登录入口",
            str(AUTOMATION_ENTRY),
            lambda: self.open_path(AUTOMATION_ENTRY.parent),
            "打开目录",
        )
        self._path_row(
            card,
            "主配置文件",
            str(PROJECT_ROOT / "config.json"),
            lambda: self.open_path(PROJECT_ROOT / "config.json"),
            "打开",
        )
        self._path_row(
            card,
            "界面状态",
            str(STATE_PATH),
            lambda: self.open_path(STATE_PATH.parent),
            "打开目录",
        )
        self._path_row(
            card,
            "任务队列",
            str(QUEUE_PATH),
            lambda: self.open_path(QUEUE_PATH.parent),
            "打开目录",
        )
        self._section_separator(card, (14, 14))

        tk.Label(
            card,
            text="任务实现状态",
            bg=SURFACE,
            fg=TEXT,
            font=FONT_BODY_BOLD,
            anchor="w",
        ).pack(fill="x")
        for task in TASK_LIST:
            row = tk.Frame(card, bg=SURFACE)
            row.pack(fill="x", pady=(9, 0))
            tk.Label(
                row,
                text=f"{task.number}. {task.label}",
                bg=SURFACE,
                fg=TEXT,
                font=FONT_SMALL,
                anchor="w",
            ).pack(side="left")
            tk.Label(
                row,
                text="已接入" if task.implemented else "待接入",
                bg=SUCCESS_SOFT if task.implemented else WARNING_SOFT,
                fg=SUCCESS if task.implemented else WARNING,
                font=FONT_TINY,
                padx=8,
                pady=2,
            ).pack(side="right")
            tk.Label(
                row,
                text=task.short_description,
                bg=SURFACE,
                fg=MUTED,
                font=FONT_TINY,
                anchor="w",
            ).pack(side="left", padx=(10, 0))

    def _path_row(
        self,
        parent: tk.Widget,
        title: str,
        path: str,
        command: Callable[[], None],
        button_text: str,
    ) -> None:
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=(8, 0))
        left = tk.Frame(row, bg=SURFACE)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left,
            text=title,
            bg=SURFACE,
            fg=TEXT,
            font=FONT_SMALL_BOLD,
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            left,
            text=path,
            bg=SURFACE,
            fg=SUBTLE,
            font=("Consolas", 8),
            anchor="w",
            justify="left",
            wraplength=760,
        ).pack(anchor="w", pady=(2, 0))
        RoundedButton(
            row,
            button_text,
            command,
            kind="secondary",
            width=88,
            height=30,
            font=FONT_SMALL,
        ).pack(side="right", padx=(10, 0))

    # -- selection and stage state ----------------------------------------

    def select_task(self, task_id: str, *, save: bool = True) -> None:
        if task_id not in TASKS:
            return
        self.state.selected_task = task_id
        for row_id, row in self.rows.items():
            row.set_selected(row_id == task_id)
        self.detail_frames[task_id].tkraise()
        if save:
            self.state.save()

    def on_task_toggled(self, task_id: str, value: bool) -> None:
        self.state.set_enabled(task_id, value)
        if self._bulk_update:
            return
        if value:
            self.select_task(task_id, save=False)
        self._refresh_state_ui()
        self.state.save()

    def _refresh_state_ui(self, *, initial: bool = False) -> None:
        enabled = self.state.enabled_tasks()
        count = len(enabled)
        self.left_count_label.configure(text=f"已选 {count} / {len(TASK_LIST)}")
        if count:
            parts = []
            for task in enabled:
                if task.id == "boss_raid":
                    stage = self.state.stages.get("boss_raid", BOSS_CROSSROAD_STAGE)
                    boss_count = self.state.boss_raid.get("count", 1)
                    parts.append(
                        f"{task.number}. {task.label}（{stage} · {boss_count}次）"
                    )
                elif task.id == "tactical_sim":
                    parts.append(
                        f"{task.number}. {task.label}（{self._tactical_row_subtitle()}）"
                    )
                elif task.id == "frontline_trial":
                    parts.append(
                        f"{task.number}. {task.label}（{self._frontline_row_subtitle()}）"
                    )
                elif task.id == "memory_storm":
                    parts.append(
                        f"{task.number}. {task.label}（{self._memory_row_subtitle()}）"
                    )
                elif task.id == "backpack":
                    parts.append(
                        f"{task.number}. {task.label}（{self._backpack_row_subtitle()}）"
                    )
                else:
                    parts.append(f"{task.number}. {task.label}")
            summary = "已选：" + "  ·  ".join(parts)
        else:
            summary = "尚未选择任务"
        self.action_summary.configure(text=summary)
        running = self.process is not None
        self.start_button.set_enabled(bool(enabled) and not running)
        self.stop_button.set_enabled(running)
        for task in TASK_LIST:
            label = self.detail_status_labels.get(task.id)
            if label is not None:
                if self.state.enabled.get(task.id):
                    label.configure(text="已勾选", bg=SUCCESS_SOFT, fg=SUCCESS)
                else:
                    label.configure(text="未勾选", bg="#F3F4F6", fg=MUTED)
        if running:
            self.top_status.configure(text="● 运行中", fg=ACCENT)
        elif self._stop_requested:
            self.top_status.configure(text="● 已停止", fg=WARNING)
        elif count:
            self.top_status.configure(text=f"● 已选 {count} 项", fg=SUCCESS)
        else:
            self.top_status.configure(text="● 就绪", fg=SUCCESS)
        if initial:
            self.left_count_label.update_idletasks()

    def _boss_detail_options_text(self) -> str:
        cfg = self.state.boss_raid
        stage = self.state.stages.get("boss_raid", BOSS_CROSSROAD_STAGE)
        lines = [
            f"执行次数：{int(cfg.get('count', 1))} 次",
            f"作战记录：{cfg.get('battle_record', '01')}",
            "次数用尽后：" + ("使用次数券" if cfg.get("use_tickets") else "停止扫荡"),
            "体力不足时："
            + (
                "使用体力药（备用能源）"
                if cfg.get("use_stamina_potions")
                else "停止扫荡"
            ),
        ]
        if stage == BOSS_CROSSROAD_STAGE:
            drop = BOSS_DROP_RANGES.get(str(cfg.get("drop_range", "drop_4")))
            lines.append(f"掉落范围：{drop['game_label'] if drop else '—'}")
        else:
            lines.append("掉落范围：仅十字路往事可用")
        return "\n".join(lines)

    def _refresh_boss_ui(self) -> None:
        stage = self.state.stages.get("boss_raid", BOSS_CROSSROAD_STAGE)
        if stage not in BOSS_STAGE_NAMES:
            stage = BOSS_CROSSROAD_STAGE
            self.state.stages["boss_raid"] = stage
        count = int(self.state.boss_raid.get("count", 1))
        if self.boss_detail_stage_label is not None:
            self.boss_detail_stage_label.configure(text=stage)
        if self.boss_detail_options_label is not None:
            self.boss_detail_options_label.configure(
                text=self._boss_detail_options_text()
            )
        row = self.rows.get("boss_raid")
        if row is not None:
            row.refresh()
        page_label = self.stage_page_labels.get("boss_raid")
        if page_label is not None:
            page_label.configure(text=f"{stage} · {count}次")

    def apply_boss_config(self, stage: str, config: dict[str, Any]) -> None:
        if stage not in BOSS_STAGE_NAMES:
            raise ValueError(f"未知的首领剿灭关卡: {stage}")
        self.state.stages["boss_raid"] = stage
        self.state.boss_raid["count"] = max(1, min(999, int(config["count"])))
        self.state.boss_raid["use_tickets"] = bool(config["use_tickets"])
        self.state.boss_raid["use_stamina_potions"] = bool(
            config["use_stamina_potions"]
        )
        record = str(config["battle_record"])
        self.state.boss_raid["battle_record"] = (
            record if record in BOSS_BATTLE_RECORDS else "01"
        )
        drop_range = str(config["drop_range"])
        self.state.boss_raid["drop_range"] = (
            drop_range if drop_range in BOSS_DROP_RANGES else "drop_4"
        )
        self.state.save()
        self._log(
            f"已更新首领剿灭设置：{stage} · {self.state.boss_raid['count']} 次 · "
            f"作战记录 {self.state.boss_raid['battle_record']}"
        )
        self._refresh_boss_ui()
        self._refresh_state_ui()

    def _tactical_row_subtitle(self) -> str:
        cfg = self.state.tactical_sim
        type_info = TACTICAL_CHIP_TYPES.get(
            str(cfg.get("chip_type")), TACTICAL_CHIP_TYPES["gamma_plus"]
        )
        color_info = TACTICAL_CHIP_COLORS.get(
            str(cfg.get("chip_color")), TACTICAL_CHIP_COLORS["red"]
        )
        count = int(cfg.get("count", 1))
        return _truncate(
            f"{type_info['short']} / {color_info['label']} · {count}次", 24
        )

    def _tactical_chip_text(self) -> str:
        cfg = self.state.tactical_sim
        type_info = TACTICAL_CHIP_TYPES.get(
            str(cfg.get("chip_type")), TACTICAL_CHIP_TYPES["gamma_plus"]
        )
        color_info = TACTICAL_CHIP_COLORS.get(
            str(cfg.get("chip_color")), TACTICAL_CHIP_COLORS["red"]
        )
        return f"{type_info['label']} / {color_info['label']}"

    def _tactical_detail_options_text(self) -> str:
        cfg = self.state.tactical_sim
        lines = [
            f"执行次数：{int(cfg.get('count', 1))} 次",
            "次数用尽后："
            + ("使用次数券" if cfg.get("use_tickets") else "停止"),
            "体力不足时："
            + (
                "使用体力药（备用能源）"
                if cfg.get("use_stamina_potions")
                else "停止"
            ),
            "每次自动演算消耗 10 点体力；不使用纯晶兑换。",
        ]
        return "\n".join(lines)

    def _refresh_tactical_ui(self) -> None:
        type_info = TACTICAL_CHIP_TYPES.get(
            str(self.state.tactical_sim.get("chip_type")),
            TACTICAL_CHIP_TYPES["gamma_plus"],
        )
        color_info = TACTICAL_CHIP_COLORS.get(
            str(self.state.tactical_sim.get("chip_color")),
            TACTICAL_CHIP_COLORS["red"],
        )
        count = int(self.state.tactical_sim.get("count", 1))
        if self.tactical_detail_chip_label is not None:
            self.tactical_detail_chip_label.configure(text=self._tactical_chip_text())
        if self.tactical_detail_options_label is not None:
            self.tactical_detail_options_label.configure(
                text=self._tactical_detail_options_text()
            )
        row = self.rows.get("tactical_sim")
        if row is not None:
            row.refresh()
        page_label = self.stage_page_labels.get("tactical_sim")
        if page_label is not None:
            page_label.configure(
                text=f"{type_info['short']} / {color_info['label']} · {count}次"
            )

    def apply_tactical_config(
        self,
        chip_type: str,
        chip_color: str,
        config: dict[str, Any],
    ) -> None:
        if chip_type not in TACTICAL_CHIP_TYPES:
            raise ValueError(f"未知的芯片类型: {chip_type}")
        if chip_color not in TACTICAL_CHIP_COLORS:
            raise ValueError(f"未知的芯片颜色: {chip_color}")
        self.state.tactical_sim["chip_type"] = chip_type
        self.state.tactical_sim["chip_color"] = chip_color
        self.state.tactical_sim["count"] = max(
            1, min(999, int(config["count"]))
        )
        self.state.tactical_sim["use_tickets"] = bool(
            config["use_tickets"]
        )
        self.state.tactical_sim["use_stamina_potions"] = bool(
            config["use_stamina_potions"]
        )
        self.state.save()
        type_label = TACTICAL_CHIP_TYPES[chip_type]["label"]
        color_label = TACTICAL_CHIP_COLORS[chip_color]["label"]
        self._log(
            f"已更新战术模拟设置：{type_label} / {color_label} · "
            f"{self.state.tactical_sim['count']} 次"
        )
        self._refresh_tactical_ui()
        self._refresh_state_ui()

    def _frontline_row_subtitle(self) -> str:
        cfg = self.state.frontline_trial
        category = FRONTIER_CATEGORIES.get(
            str(cfg.get("category")), FRONTIER_CATEGORIES["component"]
        )
        stage = FRONTIER_STAGES.get(
            str(cfg.get("stage")), FRONTIER_STAGES["chase_retreat"]
        )
        count = int(cfg.get("count", 1))
        return _truncate(
            f"{category['label']} · {stage['label']} · {count}次", 24
        )

    def _frontline_stage_text(self) -> str:
        cfg = self.state.frontline_trial
        category = FRONTIER_CATEGORIES.get(
            str(cfg.get("category")), FRONTIER_CATEGORIES["component"]
        )
        stage = FRONTIER_STAGES.get(
            str(cfg.get("stage")), FRONTIER_STAGES["chase_retreat"]
        )
        return f"{category['label']} / {stage['label']}"

    def _frontline_detail_options_text(self) -> str:
        cfg = self.state.frontline_trial
        content = FRONTIER_SWEEP_CONTENTS.get(
            str(cfg.get("sweep_content")),
            FRONTIER_SWEEP_CONTENTS["comprehensive"],
        )
        lines = [
            f"扫荡内容：{content['label']}",
            f"执行次数：{int(cfg.get('count', 1))} 次",
            "次数用尽后："
            + ("使用次数券" if cfg.get("use_tickets") else "停止"),
            "体力不足时："
            + (
                "使用体力药（备用能源）"
                if cfg.get("use_stamina_potions")
                else "停止"
            ),
            "每次扫荡消耗 20 点体力；不使用纯晶兑换。",
        ]
        return "\n".join(lines)

    def _refresh_frontline_ui(self) -> None:
        cfg = self.state.frontline_trial
        category = FRONTIER_CATEGORIES.get(
            str(cfg.get("category")), FRONTIER_CATEGORIES["component"]
        )
        stage = FRONTIER_STAGES.get(
            str(cfg.get("stage")), FRONTIER_STAGES["chase_retreat"]
        )
        count = int(cfg.get("count", 1))
        if self.frontline_detail_stage_label is not None:
            self.frontline_detail_stage_label.configure(
                text=self._frontline_stage_text()
            )
        if self.frontline_detail_options_label is not None:
            self.frontline_detail_options_label.configure(
                text=self._frontline_detail_options_text()
            )
        row = self.rows.get("frontline_trial")
        if row is not None:
            row.refresh()
        page_label = self.stage_page_labels.get("frontline_trial")
        if page_label is not None:
            page_label.configure(
                text=f"{category['label']} / {stage['label']} · {count}次"
            )

    def apply_frontline_config(
        self,
        category: str,
        stage: str,
        sweep_content: str,
        config: dict[str, Any],
    ) -> None:
        if category not in FRONTIER_CATEGORIES:
            raise ValueError(f"未知的前线试炼类别: {category}")
        if stage not in FRONTIER_CATEGORIES[category]["stages"]:
            raise ValueError(f"关卡不属于当前类别: {stage}")
        if sweep_content not in FRONTIER_SWEEP_CONTENTS:
            raise ValueError(f"未知的扫荡内容: {sweep_content}")
        self.state.frontline_trial["category"] = category
        self.state.frontline_trial["stage"] = stage
        self.state.frontline_trial["sweep_content"] = sweep_content
        self.state.frontline_trial["count"] = max(1, min(999, int(config["count"])))
        self.state.frontline_trial["use_tickets"] = bool(
            config["use_tickets"]
        )
        self.state.frontline_trial["use_stamina_potions"] = bool(
            config["use_stamina_potions"]
        )
        self.state.stages["frontline_trial"] = FRONTIER_STAGES[stage]["label"]
        self.state.save()
        category_label = FRONTIER_CATEGORIES[category]["label"]
        stage_label = FRONTIER_STAGES[stage]["label"]
        content_label = FRONTIER_SWEEP_CONTENTS[sweep_content]["label"]
        self._log(
            f"已更新前线试炼设置：{category_label} / {stage_label} · "
            f"{content_label} · {self.state.frontline_trial['count']} 次"
        )
        self._refresh_frontline_ui()
        self._refresh_state_ui()

    def _memory_row_subtitle(self) -> str:
        cfg = self.state.memory_storm
        mode = MEMORY_MODES.get(
            str(cfg.get("mode")), MEMORY_MODES["storm"]
        )
        count = int(cfg.get("count", 1))
        return _truncate(f"{mode['label']} · {count}次", 24)

    def _memory_mode_text(self) -> str:
        cfg = self.state.memory_storm
        mode = MEMORY_MODES.get(
            str(cfg.get("mode")), MEMORY_MODES["storm"]
        )
        return mode["label"]

    def _memory_detail_options_text(self) -> str:
        cfg = self.state.memory_storm
        lines = [
            f"执行次数：{int(cfg.get('count', 1))} 次",
            "体力不足时："
            + (
                "使用体力药（备用能源）"
                if cfg.get("use_stamina_potions")
                else "停止"
            ),
            "每次扫荡消耗 40 点体力；不使用纯晶兑换。",
            "模式只点最外层，不切换联军特训的常规/无尽子模式。",
        ]
        return "\n".join(lines)

    def _refresh_memory_ui(self) -> None:
        cfg = self.state.memory_storm
        mode = MEMORY_MODES.get(
            str(cfg.get("mode")), MEMORY_MODES["storm"]
        )
        count = int(cfg.get("count", 1))
        if self.memory_detail_mode_label is not None:
            self.memory_detail_mode_label.configure(
                text=self._memory_mode_text()
            )
        if self.memory_detail_options_label is not None:
            self.memory_detail_options_label.configure(
                text=self._memory_detail_options_text()
            )
        row = self.rows.get("memory_storm")
        if row is not None:
            row.refresh()
        page_label = self.stage_page_labels.get("memory_storm")
        if page_label is not None:
            page_label.configure(text=f"{mode['label']} · {count}次")

    def apply_memory_config(self, mode: str, config: dict[str, Any]) -> None:
        if mode not in MEMORY_MODES:
            raise ValueError(f"未知的记忆风暴模式: {mode}")
        self.state.memory_storm["mode"] = mode
        self.state.memory_storm["count"] = max(
            1, min(999, int(config["count"]))
        )
        self.state.memory_storm["use_stamina_potions"] = bool(
            config["use_stamina_potions"]
        )
        self.state.stages["memory_storm"] = MEMORY_MODES[mode]["label"]
        self.state.save()
        mode_label = MEMORY_MODES[mode]["label"]
        self._log(
            f"已更新记忆风暴设置：{mode_label} · "
            f"{self.state.memory_storm['count']} 次"
        )
        self._refresh_memory_ui()
        self._refresh_state_ui()

    def _backpack_target_text(self) -> str:
        cfg = self.state.backpack
        try:
            category, item, _index = backpack_item(
                str(cfg.get("category")), str(cfg.get("target"))
            )
        except KeyError:
            return "未选择"
        return f"{item['list_name']}（{category['label']}）"

    def _backpack_row_subtitle(self) -> str:
        cfg = self.state.backpack
        try:
            _category, item, _index = backpack_item(
                str(cfg.get("category")), str(cfg.get("target"))
            )
        except KeyError:
            return "未选择背包"
        craft = bool(cfg.get("craft", True)) and item["id"] == "basic_random_a"
        suffix = "自动制作" if craft else "详情校验"
        return _truncate(
            f"{item['list_name']} · {suffix} · "
            f"{int(cfg.get('count', 1))}次",
            32,
        )

    def _backpack_detail_options_text(self) -> str:
        cfg = self.state.backpack
        try:
            category, item, _index = backpack_item(
                str(cfg.get("category")), str(cfg.get("target"))
            )
        except KeyError:
            return "请选择背包分类和目标。"
        craft = bool(cfg.get("craft", True)) and item["id"] == "basic_random_a"
        if craft:
            lines = [
                f"分类：{category['label']}",
                f"左侧列表：{item['list_name']}",
                f"详情名字：{item['detail_name']}",
                f"制作次数：{int(cfg.get('count', 1))} 次",
                "材料：读取右下角剩余数量，优先使用 4 种不同材料，"
                "按剩余数量从多到少填满 4 格。",
                "制作后游戏会清空材料格，脚本在每次制作前重新选满 4 格。",
                "处理“获得道具”界面；材料不足时停止。",
            ]
        else:
            lines = [
                f"分类：{category['label']}",
                f"左侧列表：{item['list_name']}",
                f"详情名字：{item['detail_name']}",
                f"重复校验：{int(cfg.get('count', 1))} 次",
                "只打开详情并保存截图，不点击“制作”，不消耗材料。",
            ]
        if item.get("style_label"):
            lines.insert(3, f"样式标签：{item['style_label']}")
        return "\n".join(lines)

    def _refresh_backpack_ui(self) -> None:
        cfg = self.state.backpack
        try:
            _category, item, _index = backpack_item(
                str(cfg.get("category")), str(cfg.get("target"))
            )
            target_name = str(item["list_name"])
        except KeyError:
            target_name = "未选择"
        if self.backpack_detail_target_label is not None:
            self.backpack_detail_target_label.configure(
                text=self._backpack_target_text()
            )
        if self.backpack_detail_options_label is not None:
            self.backpack_detail_options_label.configure(
                text=self._backpack_detail_options_text()
            )
        row = self.rows.get("backpack")
        if row is not None:
            row.refresh()
        page_label = self.stage_page_labels.get("backpack")
        if page_label is not None:
            craft = (
                bool(cfg.get("craft", True))
                and str(cfg.get("target")) == "basic_random_a"
            )
            suffix = "自动制作" if craft else "详情校验"
            page_label.configure(
                text=f"{target_name} · {suffix} · "
                f"{int(cfg.get('count', 1))}次"
            )

    def apply_backpack_config(
        self,
        category: str,
        target: str,
        config: dict[str, Any],
    ) -> None:
        try:
            category_info, item, _index = backpack_item(category, target)
        except KeyError as exc:
            raise ValueError(str(exc)) from exc
        self.state.backpack["category"] = category
        self.state.backpack["target"] = target
        self.state.backpack["count"] = max(
            1, min(999, int(config.get("count", 1)))
        )
        self.state.backpack["craft"] = bool(config.get("craft", True))
        self.state.stages["backpack"] = backpack_selection_label(category, target)
        self.state.save()
        self._log(
            f"已更新背包制作设置：{category_info['label']} / "
            f"{item['list_name']} · {self.state.backpack['count']} 次 · "
            f"{'实际制作' if self.state.backpack['craft'] and target == 'basic_random_a' else '详情校验'}"
        )
        self._refresh_backpack_ui()
        self._refresh_state_ui()

    def select_all(self) -> None:
        self._bulk_update = True
        try:
            for task in TASK_LIST:
                self.state.enabled[task.id] = True
                self.variables[task.id].set(True)
        finally:
            self._bulk_update = False
        self._refresh_state_ui()
        self.state.save()

    def clear_all(self) -> None:
        self._bulk_update = True
        try:
            for task in TASK_LIST:
                self.state.enabled[task.id] = False
                self.variables[task.id].set(False)
        finally:
            self._bulk_update = False
        self._refresh_state_ui()
        self.state.save()

    def open_stage_dialog(self, task_id: str) -> None:
        task = TASKS.get(task_id)
        if task is None or not task.has_stage:
            return
        self.select_task(task_id)
        if task_id == "boss_raid":
            if self.boss_dialog is not None and self.boss_dialog.winfo_exists():
                self.boss_dialog.lift()
                self.boss_dialog.focus_force()
                return
            self.boss_dialog = BossSettingsDialog(
                self,
                task,
                self.state.stages.get("boss_raid", BOSS_CROSSROAD_STAGE),
                self.state.boss_raid,
                self.apply_boss_config,
            )
            return
        if task_id == "tactical_sim":
            if (
                self.tactical_dialog is not None
                and self.tactical_dialog.winfo_exists()
            ):
                self.tactical_dialog.lift()
                self.tactical_dialog.focus_force()
                return
            self.tactical_dialog = TacticalSettingsDialog(
                self,
                task,
                self.state.tactical_sim,
                self.apply_tactical_config,
            )
            return
        if task_id == "frontline_trial":
            if (
                self.frontline_dialog is not None
                and self.frontline_dialog.winfo_exists()
            ):
                self.frontline_dialog.lift()
                self.frontline_dialog.focus_force()
                return
            self.frontline_dialog = FrontlineSettingsDialog(
                self,
                task,
                self.state.frontline_trial,
                self.apply_frontline_config,
            )
            return
        if task_id == "memory_storm":
            if (
                self.memory_dialog is not None
                and self.memory_dialog.winfo_exists()
            ):
                self.memory_dialog.lift()
                self.memory_dialog.focus_force()
                return
            self.memory_dialog = MemorySettingsDialog(
                self,
                task,
                self.state.memory_storm,
                self.apply_memory_config,
            )
            return
        if task_id == "backpack":
            if (
                self.backpack_dialog is not None
                and self.backpack_dialog.winfo_exists()
            ):
                self.backpack_dialog.lift()
                self.backpack_dialog.focus_force()
                return
            self.backpack_dialog = BackpackSettingsDialog(
                self,
                task,
                self.state.backpack,
                self.apply_backpack_config,
            )
            return
        if self.stage_dialog is not None and self.stage_dialog.winfo_exists():
            self.stage_dialog.lift()
            self.stage_dialog.focus_force()
            return
        self.stage_dialog = StageDialog(
            self,
            task,
            self.state.stages.get(task_id, DEFAULT_STAGE),
            self.state.presets.get(task_id, [DEFAULT_STAGE]),
        )

    def apply_stage(self, task_id: str, stage: str) -> None:
        if task_id == "boss_raid":
            if stage not in BOSS_STAGE_NAMES:
                return
            self.state.set_stage(task_id, stage)
        else:
            self.state.set_stage(task_id, stage)
        self.state.save()
        task = TASKS[task_id]
        self._log(f"已设置 {task.label} 关卡：{self.state.stages[task_id]}")
        if task_id == "boss_raid":
            self._refresh_boss_ui()
        row = self.rows.get(task_id)
        if row is not None:
            row.refresh()
        label = self.detail_stage_labels.get(task_id)
        if label is not None:
            label.configure(text=self.state.stages[task_id])
        stage_page_label = self.stage_page_labels.get(task_id)
        if stage_page_label is not None:
            stage_page_label.configure(text=self.state.stages[task_id])
        self._refresh_state_ui()

    def add_preset(self, task_id: str, stage: str) -> list[str]:
        self.state.add_preset(task_id, stage)
        self.state.save()
        return self.state.presets.get(task_id, [])

    # -- execution ---------------------------------------------------------

    def start_execution(self) -> None:
        if self.process is not None:
            return
        enabled = self.state.enabled_tasks()
        if not enabled:
            messagebox.showinfo("开始执行", "请至少勾选一个任务。", parent=self)
            return

        self.state.save()
        queue_path = self.queue_path()
        try:
            queue_path.write_text(
                json.dumps(self.state.queue_payload(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            messagebox.showerror("保存任务队列失败", str(exc), parent=self)
            return

        self._stop_requested = False
        self.show_page("logs")
        self._log("===== 开始执行 =====", "accent")
        for task in enabled:
            suffix = ""
            if task.id == "boss_raid":
                stage = self.state.stages.get("boss_raid", BOSS_CROSSROAD_STAGE)
                cfg = self.state.boss_raid
                suffix = (
                    f" · {stage} · {cfg.get('count', 1)} 次 · "
                    f"作战记录 {cfg.get('battle_record', '01')}"
                )
            elif task.id == "tactical_sim":
                type_info = TACTICAL_CHIP_TYPES.get(
                    str(self.state.tactical_sim.get("chip_type")),
                    TACTICAL_CHIP_TYPES["gamma_plus"],
                )
                color_info = TACTICAL_CHIP_COLORS.get(
                    str(self.state.tactical_sim.get("chip_color")),
                    TACTICAL_CHIP_COLORS["red"],
                )
                suffix = (
                    f" · {type_info['label']} / {color_info['label']} · "
                    f"{self.state.tactical_sim.get('count', 1)} 次"
                )
            elif task.id == "frontline_trial":
                category = FRONTIER_CATEGORIES.get(
                    str(self.state.frontline_trial.get("category")),
                    FRONTIER_CATEGORIES["component"],
                )
                stage = FRONTIER_STAGES.get(
                    str(self.state.frontline_trial.get("stage")),
                    FRONTIER_STAGES["chase_retreat"],
                )
                content = FRONTIER_SWEEP_CONTENTS.get(
                    str(self.state.frontline_trial.get("sweep_content")),
                    FRONTIER_SWEEP_CONTENTS["comprehensive"],
                )
                suffix = (
                    f" · {category['label']} / {stage['label']} · "
                    f"{content['label']} · "
                    f"{self.state.frontline_trial.get('count', 1)} 次"
                )
            elif task.id == "memory_storm":
                mode = MEMORY_MODES.get(
                    str(self.state.memory_storm.get("mode")),
                    MEMORY_MODES["storm"],
                )
                suffix = (
                    f" · {mode['label']} · "
                    f"{self.state.memory_storm.get('count', 1)} 次"
                )
            elif task.id == "backpack":
                craft = (
                    bool(self.state.backpack.get("craft", True))
                    and str(self.state.backpack.get("target")) == "basic_random_a"
                )
                suffix = (
                    f" · {self._backpack_row_subtitle()} · "
                    f"{'实际制作' if craft else '仅打开详情'}"
                )
            elif task.has_stage:
                suffix = f" · 关卡：{self.state.stages.get(task.id, DEFAULT_STAGE)}"
            pending = "" if task.implemented else "（执行器待接入）"
            self._log(f"  {task.number}. {task.label}{suffix}{pending}")

        pending_tasks = [task for task in enabled if not task.implemented]
        implemented_tasks = [task for task in enabled if task.implemented]
        if not implemented_tasks:
            self._log("本次勾选的任务都还没有接入执行器。", "warning")
            if pending_tasks:
                names = "、".join(task.label for task in pending_tasks)
                self._log(f"尚未接入执行器的任务：{names}。", "warning")
            self._refresh_state_ui()
            messagebox.showinfo(
                "任务队列已保存",
                "本次选择已保存到 task_queue.json。\n"
                "当前已接入的任务是“开始游戏”“首领剿灭”“战术模拟”"
                "“前线试炼”“记忆风暴”和“背包制作”。",
                parent=self,
            )
            return

        if not self.state.enabled.get("start_game") and (
            self.state.enabled.get("boss_raid")
            or self.state.enabled.get("tactical_sim")
            or self.state.enabled.get("frontline_trial")
            or self.state.enabled.get("memory_storm")
            or self.state.enabled.get("backpack")
        ):
            self._log(
                "未勾选“开始游戏”，将假设游戏已经登录并停留在主界面。",
                "warning",
            )
        if pending_tasks:
            names = "、".join(task.label for task in pending_tasks)
            self._log(
                f"注意：{names} 的执行器尚未接入，本次会跳过这些任务。",
                "warning",
            )
        self._launch_tasks()

    def _launch_tasks(self) -> None:
        if not TASK_RUNNER_ENTRY.is_file():
            self._log(f"找不到任务执行入口：{TASK_RUNNER_ENTRY}", "error")
            return
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.process = subprocess.Popen(
                [
                    sys.executable,
                    str(TASK_RUNNER_ENTRY),
                    "--queue",
                    str(self.queue_path()),
                ],
                cwd=str(PROJECT_ROOT),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creation_flags,
            )
        except OSError as exc:
            self.process = None
            self._log(f"启动任务执行器失败：{exc}", "error")
            self._refresh_state_ui()
            return
        self._worker = threading.Thread(
            target=self._read_process, args=(self.process,), daemon=True
        )
        self._worker.start()
        self._refresh_state_ui()
        self._log("已启动 task_runner.py，按任务队列开始执行……", "accent")

    def _read_process(self, process: subprocess.Popen[str]) -> None:
        try:
            if process.stdout is not None:
                for line in process.stdout:
                    self._output_queue.put(("line", line.rstrip("\r\n")))
        except (OSError, ValueError):
            pass
        finally:
            # stdout can reach EOF a few milliseconds before the process is
            # fully reaped.  poll() would return None in that window and a
            # successful login would be reported as a failure.
            try:
                return_code = process.wait()
            except (OSError, ValueError):
                return_code = process.poll()
            self._output_queue.put(("done", return_code))

    def _poll_output(self) -> None:
        try:
            while True:
                kind, payload = self._output_queue.get_nowait()
                if kind == "line":
                    self._append_process_line(str(payload))
                elif kind == "done":
                    self._finish_process(payload)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(80, self._poll_output)

    def _append_process_line(self, line: str) -> None:
        level = "normal"
        lower = line.lower()
        if "error" in lower or "traceback" in lower or "异常退出" in line:
            level = "error"
        elif "warning" in lower or "失败" in line or "超时" in line:
            level = "warning"
        elif "流程完成" in line or "已到达主界面" in line:
            level = "success"
        self._write_log(line, level=level, timestamp=False)

    def _finish_process(self, returncode: Any) -> None:
        self.process = None
        self._worker = None
        code = returncode if isinstance(returncode, int) else -1
        pending_tasks = [
            task for task in self.state.enabled_tasks() if not task.implemented
        ]
        if self._stop_requested:
            self._log("已停止任务队列执行。", "warning")
        elif code == 0:
            self._log("任务队列执行完成。", "success")
        else:
            self._log(
                f"任务执行器结束，返回码 {code}。请查看上方日志和失败截图。",
                "error",
            )
        if pending_tasks and code == 0 and not self._stop_requested:
            names = "、".join(task.label for task in pending_tasks)
            self._log(
                f"{names} 的执行器仍待接入，未执行这些玩法任务。", "warning"
            )
        self._stop_requested = False
        self._refresh_state_ui()

    def stop_execution(self) -> None:
        if self.process is None:
            return
        self._stop_requested = True
        self._log("正在停止任务执行……", "warning")
        try:
            self.process.terminate()
        except OSError as exc:
            self._log(f"停止失败：{exc}", "error")
        self._refresh_state_ui()

    # -- logs and files ----------------------------------------------------

    def queue_path(self) -> Path:
        return QUEUE_PATH

    def _log(self, message: str, level: str = "normal") -> None:
        self._write_log(message, level=level, timestamp=True)

    def _write_log(
        self, message: str, *, level: str = "normal", timestamp: bool = True
    ) -> None:
        safe_level = level if level in {"normal", "muted", "success", "warning", "error"} else "normal"
        stamp = f"[{datetime.now().strftime('%H:%M:%S')}] " if timestamp else ""
        text = f"{stamp}{message}"
        if hasattr(self, "log_text") and self.log_text is not None:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", text + "\n", safe_level)
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        try:
            with self.log_file.open("a", encoding="utf-8") as handle:
                handle.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
        except OSError:
            pass

    def clear_log(self) -> None:
        if not hasattr(self, "log_text"):
            return
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def open_path(self, path: Path) -> None:
        try:
            target = Path(path)
            if not target.exists():
                messagebox.showwarning("路径不存在", str(target), parent=self)
                return
            os.startfile(str(target))
        except OSError as exc:
            messagebox.showerror("打开失败", str(exc), parent=self)

    # -- close -------------------------------------------------------------

    def on_close(self) -> None:
        if self.process is not None:
            if not messagebox.askyesno(
                "退出任务调度台",
                "任务队列仍在运行，确定停止并退出吗？",
                parent=self,
            ):
                return
            try:
                self.process.terminate()
            except OSError:
                pass
        try:
            self.state.window_geometry = self.geometry()
            self.state.save()
        except (OSError, tk.TclError):
            pass
        self.destroy()


def main() -> int:
    ensure_dpi_awareness()
    try:
        app = Dashboard()
    except Exception as exc:  # pragma: no cover - startup diagnostics only
        try:
            messagebox.showerror("启动失败", f"任务调度台启动失败：\n{exc}")
        except tk.TclError:
            print(exc, file=sys.stderr)
        return 1
    try:
        app.mainloop()
    except KeyboardInterrupt:
        app.on_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

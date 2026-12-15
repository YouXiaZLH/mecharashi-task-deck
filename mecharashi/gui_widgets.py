"""Small custom Tk widgets used by the task dashboard."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

# Palette -------------------------------------------------------------------

PAGE_BG = "#F3F5FA"
SURFACE = "#FFFFFF"
TEXT = "#182233"
MUTED = "#6B7280"
SUBTLE = "#8A94A6"
BORDER = "#E2E7F0"
ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
ACCENT_PRESSED = "#1E40AF"
ACCENT_SOFT = "#EEF4FF"
ACCENT_BORDER = "#C7DAFF"
SUCCESS = "#15803D"
SUCCESS_SOFT = "#EAF8EF"
WARNING = "#B45309"
WARNING_SOFT = "#FFF7E8"
WARNING_BORDER = "#F3DFB8"
DISABLED_BG = "#D8E0EC"
DISABLED_FG = "#F7F9FC"


def rounded_rect_points(
    x0: float, y0: float, x1: float, y1: float, radius: float
) -> list[float]:
    radius = max(0.0, min(radius, (x1 - x0) / 2, (y1 - y0) / 2))
    return [
        x0 + radius,
        y0,
        x1 - radius,
        y0,
        x1,
        y0,
        x1,
        y0 + radius,
        x1,
        y1 - radius,
        x1,
        y1,
        x1 - radius,
        y1,
        x0 + radius,
        y1,
        x0,
        y1,
        x0,
        y1 - radius,
        x0,
        y0 + radius,
        x0,
        y0,
    ]


class Tooltip:
    """Lightweight hover tooltip for Tk widgets."""

    def __init__(self, widget: tk.Widget, text: str, *, delay: int = 500) -> None:
        self.widget = widget
        self.text = text
        self.delay = delay
        self._job: str | None = None
        self.window: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        self._job = self.widget.after(self.delay, self._show)

    def _cancel(self) -> None:
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _show(self) -> None:
        self._job = None
        if self.window is not None or not self.text:
            return
        x = self.widget.winfo_rootx() + 10
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        window = tk.Toplevel(self.widget)
        window.wm_overrideredirect(True)
        window.wm_geometry(f"+{x}+{y}")
        window.attributes("-topmost", True)
        frame = tk.Frame(window, bg="#1F2937", padx=9, pady=5)
        frame.pack()
        tk.Label(
            frame,
            text=self.text,
            bg="#1F2937",
            fg="#FFFFFF",
            font=("Microsoft YaHei UI", 9),
            justify="left",
        ).pack()
        self.window = window

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self.window is not None:
            try:
                self.window.destroy()
            except tk.TclError:
                pass
            self.window = None


class CheckBox(tk.Canvas):
    """Round-cornered blue checkbox drawn on a Canvas."""

    def __init__(
        self,
        parent: tk.Widget,
        variable: tk.BooleanVar,
        *,
        command: Callable[[], None] | None = None,
        background: str = SURFACE,
        size: int = 22,
    ) -> None:
        super().__init__(
            parent,
            width=size + 6,
            height=size + 6,
            bg=background,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.variable = variable
        self.command = command
        self.size = size
        self.background = background
        self._hover = False
        self._trace_id = self.variable.trace_add("write", self._on_variable_change)
        self.bind("<Button-1>", self._toggle)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._draw()

    def _on_variable_change(self, *_args) -> None:
        self._draw()

    def set_background(self, color: str) -> None:
        if color == self.background:
            return
        self.background = color
        self.configure(bg=color)
        self._draw()

    def _enter(self, _event) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event) -> None:
        self._hover = False
        self._draw()

    def _toggle(self, _event) -> str:
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()
        return "break"

    def _draw(self) -> None:
        self.delete("all")
        x0, y0 = 3, 3
        x1, y1 = x0 + self.size, y0 + self.size
        selected = bool(self.variable.get())
        if selected:
            fill = ACCENT
            outline = ACCENT
            width = 1
        else:
            fill = "#FFFFFF"
            outline = ACCENT if self._hover else "#C9D3E2"
            width = 2 if self._hover else 1

        self.create_polygon(
            rounded_rect_points(x0, y0, x1, y1, 5),
            smooth=True,
            splinesteps=24,
            fill=fill,
            outline=outline,
            width=width,
        )
        if selected:
            self.create_line(
                x0 + 5.2,
                y0 + self.size * 0.52,
                x0 + self.size * 0.43,
                y0 + self.size * 0.73,
                x0 + self.size * 0.80,
                y0 + self.size * 0.30,
                fill="#FFFFFF",
                width=2.2,
                capstyle=tk.ROUND,
                joinstyle=tk.ROUND,
            )

    def destroy(self) -> None:
        try:
            self.variable.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass
        super().destroy()


class RadioDot(tk.Canvas):
    """A small custom radio indicator bound to a ``StringVar``."""

    def __init__(
        self,
        parent: tk.Widget,
        variable: tk.StringVar,
        value: str,
        *,
        command: Callable[[], None] | None = None,
        background: str = SURFACE,
        size: int = 20,
        enabled: bool = True,
    ) -> None:
        super().__init__(
            parent,
            width=size + 6,
            height=size + 6,
            bg=background,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.variable = variable
        self.value = value
        self.command = command
        self.background = background
        self.size = size
        self.enabled = enabled
        self._hover = False
        self._trace_id = self.variable.trace_add("write", self._on_variable_change)
        self.bind("<Button-1>", self._toggle)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._draw()

    def _on_variable_change(self, *_args) -> None:
        self._draw()

    def set_background(self, color: str) -> None:
        if color == self.background:
            return
        self.background = color
        self.configure(bg=color)
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self.enabled:
            return
        self.enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def _enter(self, _event) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event) -> None:
        self._hover = False
        self._draw()

    def _toggle(self, _event) -> str:
        if self.enabled:
            self.variable.set(self.value)
            if self.command:
                self.command()
        return "break"

    def _draw(self) -> None:
        self.delete("all")
        center = 3 + self.size / 2
        radius = self.size / 2
        selected = self.variable.get() == self.value
        if not self.enabled:
            outline = "#D8DEE8"
            fill = "#F3F4F6"
            inner = "#D8DEE8"
        elif selected:
            outline = ACCENT
            fill = "#FFFFFF"
            inner = ACCENT
        else:
            outline = ACCENT if self._hover else "#C9D3E2"
            fill = "#FFFFFF"
            inner = None
        self.create_oval(
            center - radius,
            center - radius,
            center + radius,
            center + radius,
            fill=fill,
            outline=outline,
            width=2 if (self._hover and not selected) else 1,
        )
        if inner:
            inner_radius = radius * 0.50
            self.create_oval(
                center - inner_radius,
                center - inner_radius,
                center + inner_radius,
                center + inner_radius,
                fill=inner,
                outline=inner,
            )

    def destroy(self) -> None:
        try:
            self.variable.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass
        super().destroy()


class RoundedButton(tk.Canvas):
    """A small flat button with rounded corners and hover/press states."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command: Callable[[], None],
        *,
        kind: str = "primary",
        width: int = 120,
        height: int = 36,
        font: tuple = ("Microsoft YaHei UI", 10),
        background: str = SURFACE,
        tooltip: str | None = None,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=background,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.text = text
        self.command = command
        self.kind = kind
        self.button_width = width
        self.button_height = height
        self.font = font
        self.background = background
        self._enabled = True
        self._hover = False
        self._pressed = False
        self._text = ""
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        if tooltip:
            Tooltip(self, tooltip)
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self._enabled:
            return
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def set_text(self, text: str) -> None:
        if text == self.text:
            return
        self.text = text
        self._draw()

    def _enter(self, _event) -> None:
        if self._enabled:
            self._hover = True
            self._draw()

    def _leave(self, _event) -> None:
        self._hover = False
        self._pressed = False
        self._draw()

    def _press(self, _event) -> None:
        if self._enabled:
            self._pressed = True
            self._draw()

    def _release(self, event) -> None:
        if not self._enabled:
            return
        inside = 0 <= event.x <= self.button_width and 0 <= event.y <= self.button_height
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        if was_pressed and inside:
            self.command()

    def _colors(self) -> tuple[str, str, str | None, int]:
        if not self._enabled:
            if self.kind == "primary":
                return DISABLED_BG, DISABLED_FG, None, 0
            return "#F7F8FB", "#B4BDCC", "#E8ECF3", 1
        if self.kind == "primary":
            fill = ACCENT_PRESSED if self._pressed else (ACCENT_HOVER if self._hover else ACCENT)
            return fill, "#FFFFFF", None, 0
        if self.kind == "ghost":
            fill = "#E7EFFF" if self._hover or self._pressed else self.background
            return fill, ACCENT, None, 0
        fill = "#F4F8FF" if self._hover or self._pressed else "#FFFFFF"
        return fill, TEXT, ACCENT if self._hover else BORDER, 1

    def _draw(self) -> None:
        self.delete("all")
        fill, foreground, outline, line_width = self._colors()
        x0, y0 = 2, 2
        x1, y1 = self.button_width - 2, self.button_height - 2
        if self.kind == "ghost" and not self._hover and not self._pressed:
            fill = self.background
        self.create_polygon(
            rounded_rect_points(x0, y0, x1, y1, 8),
            smooth=True,
            splinesteps=24,
            fill=fill,
            outline=outline or fill,
            width=line_width,
        )
        self.create_text(
            self.button_width / 2,
            self.button_height / 2,
            text=self.text,
            fill=foreground,
            font=self.font,
        )

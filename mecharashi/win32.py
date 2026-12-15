"""Small Win32 wrapper for finding, focusing, capturing and clicking windows.

Only Windows is supported.  The module deliberately keeps third-party
dependencies out of the window/input layer so screenshots and clicks use
physical pixel coordinates consistently.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

# Types / constants ---------------------------------------------------------

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SW_RESTORE = 9
SW_SHOW = 5
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
GWL_STYLE = -16
GWL_EXSTYLE = -20
SM_CXSCREEN = 0
SM_CYSCREEN = 1
SPI_GETWORKAREA = 0x0030
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_WHEEL = 0x0800

user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.IsZoomed.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.AdjustWindowRectEx.argtypes = [
    ctypes.POINTER(wintypes.RECT),
    wintypes.DWORD,
    wintypes.BOOL,
    wintypes.DWORD,
]
user32.AdjustWindowRectEx.restype = wintypes.BOOL
user32.SystemParametersInfoW.argtypes = [
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    wintypes.UINT,
]
user32.SystemParametersInfoW.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.mouse_event.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
]
user32.mouse_event.restype = None

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def ensure_dpi_awareness() -> None:
    """Make window rectangles and screenshots use physical pixels.

    The game runs at high DPI (for example 2560x1440 at 125% scaling).  Without
    this call SetCursorPos/GetWindowRect use logical coordinates while
    ImageGrab returns physical pixels, which makes clicks land in the wrong
    place.
    """

    try:
        # PER_MONITOR_AWARE_V2 = -4
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except (AttributeError, OSError):
        pass

    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except (AttributeError, OSError):
        try:
            user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


ensure_dpi_awareness()


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    rect: tuple[int, int, int, int]
    client_origin: tuple[int, int]
    client_size: tuple[int, int]
    process_path: str | None = None

    @property
    def width(self) -> int:
        return self.rect[2] - self.rect[0]

    @property
    def height(self) -> int:
        return self.rect[3] - self.rect[1]

    @property
    def client_left(self) -> int:
        return self.client_origin[0]

    @property
    def client_top(self) -> int:
        return self.client_origin[1]

    @property
    def client_width(self) -> int:
        return self.client_size[0]

    @property
    def client_height(self) -> int:
        return self.client_size[1]


def _window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def _window_class(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, len(buffer))
    return buffer.value


def _process_path(pid: int) -> str | None:
    if not pid:
        return None
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(2048)
        size = wintypes.DWORD(len(buffer))
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
        return buffer.value if ok else None
    finally:
        kernel32.CloseHandle(handle)


def _same_path(left: str | os.PathLike[str] | None, right: str | os.PathLike[str] | None) -> bool:
    if not left or not right:
        return False
    return os.path.normcase(os.path.abspath(str(left))) == os.path.normcase(
        os.path.abspath(str(right))
    )


def get_window_info(hwnd: int) -> WindowInfo:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise OSError("GetWindowRect failed for window %s" % hwnd)
    client_rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(client_rect)):
        raise OSError("GetClientRect failed for window %s" % hwnd)
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return WindowInfo(
        hwnd=int(hwnd),
        title=_window_text(hwnd),
        class_name=_window_class(hwnd),
        rect=(rect.left, rect.top, rect.right, rect.bottom),
        client_origin=(origin.x, origin.y),
        client_size=(client_rect.right - client_rect.left, client_rect.bottom - client_rect.top),
        process_path=_process_path(pid.value),
    )


def visible_windows() -> list[WindowInfo]:
    handles: list[int] = []

    @WNDENUMPROC
    def callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            handles.append(int(hwnd))
        return True

    user32.EnumWindows(callback, 0)
    result: list[WindowInfo] = []
    for hwnd in handles:
        try:
            result.append(get_window_info(hwnd))
        except OSError:
            continue
    return result


def find_game_window(
    exe_path: str | os.PathLike[str],
    *,
    title_contains: str | None = None,
    class_name: str | None = None,
) -> WindowInfo | None:
    """Find the game's main window by process path and/or title/class."""

    windows = visible_windows()

    def matches_path(win: WindowInfo) -> bool:
        return _same_path(win.process_path, exe_path)

    def matches_title(win: WindowInfo) -> bool:
        return bool(title_contains) and title_contains.casefold() in win.title.casefold()

    def matches_class(win: WindowInfo) -> bool:
        return bool(class_name) and win.class_name == class_name

    exact: list[WindowInfo] = []
    fallback: list[WindowInfo] = []
    for win in windows:
        # Loading windows may still have an empty title, so process path is the
        # strongest signal.  Keep title/class as a fallback for unusual builds.
        if matches_path(win) and (not class_name or matches_class(win)):
            exact.append(win)
        elif matches_title(win) and (not class_name or matches_class(win)):
            fallback.append(win)

    candidates = exact or fallback
    if not candidates:
        return None
    return max(candidates, key=lambda win: win.client_size[0] * win.client_size[1])


def find_window_by_title(title_contains: str) -> WindowInfo | None:
    needle = title_contains.casefold()
    for win in visible_windows():
        if needle and needle in win.title.casefold():
            return win
    return None


def wait_for_game_window(
    exe_path: str | os.PathLike[str],
    *,
    title_contains: str | None,
    class_name: str | None,
    timeout: float,
    interval: float = 0.5,
) -> WindowInfo | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        win = find_game_window(
            exe_path, title_contains=title_contains, class_name=class_name
        )
        if win is not None:
            return win
        time.sleep(interval)
    return None


def get_client_size(hwnd: int) -> tuple[int, int]:
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise OSError("无法读取窗口客户区大小")
    return (rect.right - rect.left, rect.bottom - rect.top)


def _work_area() -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return (rect.left, rect.top, rect.right, rect.bottom)
    return (0, 0, user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN))


def set_client_size(hwnd: int, width: int, height: int) -> tuple[int, int]:
    """Resize *hwnd* so its client area is exactly width x height.

    A normal window keeps its title bar and is centered in the desktop work
    area when it fits.  If the client area cannot fit together with the frame,
    the frame is placed just above the top/left screen edge so the client area
    itself still occupies the requested pixels (used for e.g. 2560x1440 on a
    2560x1440 monitor).  Only the game window is touched; captures continue to
    read the client area exclusively.
    """

    if width <= 0 or height <= 0:
        raise ValueError("分辨率必须为正数")
    if not user32.IsWindow(hwnd):
        raise OSError("游戏窗口不存在")
    screen_width = int(user32.GetSystemMetrics(SM_CXSCREEN))
    screen_height = int(user32.GetSystemMetrics(SM_CYSCREEN))
    if width > screen_width or height > screen_height:
        raise ValueError(
            f"目标分辨率 {width}x{height} 大于当前主显示器 "
            f"{screen_width}x{screen_height}"
        )
    if user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)

    style = int(user32.GetWindowLongPtrW(hwnd, GWL_STYLE))
    exstyle = int(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE))
    frame = wintypes.RECT(0, 0, width, height)
    if not user32.AdjustWindowRectEx(
        ctypes.byref(frame), style, False, exstyle
    ):
        raise OSError("计算窗口边框失败")
    outer_width = frame.right - frame.left
    outer_height = frame.bottom - frame.top

    left, top, right, bottom = _work_area()
    if width > (right - left) or height > (bottom - top):
        # Full-client placement: the frame/title bar is off-screen.
        x = left - frame.left
        y = top - frame.top
    else:
        x = left + ((right - left) - outer_width) // 2
        y = top + ((bottom - top) - outer_height) // 2

    ok = user32.SetWindowPos(
        hwnd,
        0,
        int(x),
        int(y),
        int(outer_width),
        int(outer_height),
        SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )
    if not ok:
        raise OSError("调整游戏窗口大小失败")
    time.sleep(0.35)
    actual = get_client_size(hwnd)
    if actual != (width, height):
        raise OSError(
            f"窗口客户区未达到目标分辨率: {actual[0]}x{actual[1]}"
        )
    logger.info("游戏客户区已调整为 %dx%d", width, height)
    return actual


def is_foreground(hwnd: int) -> bool:
    return int(user32.GetForegroundWindow() or 0) == int(hwnd)


def focus_window(hwnd: int, timeout: float = 1.0) -> bool:
    """Restore and activate *hwnd*.  Returns True when it is foreground."""

    if not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    if is_foreground(hwnd):
        return True

    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    current_thread = kernel32.GetCurrentThreadId()
    foreground = user32.GetForegroundWindow()
    foreground_thread = (
        user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
    )

    # AttachThreadInput lets a background process transfer focus reliably in
    # the common case where Windows' foreground lock would reject
    # SetForegroundWindow.
    attached_target = False
    attached_foreground = False
    try:
        if current_thread != target_thread:
            attached_target = bool(
                user32.AttachThreadInput(current_thread, target_thread, True)
            )
        if foreground_thread and current_thread != foreground_thread:
            attached_foreground = bool(
                user32.AttachThreadInput(current_thread, foreground_thread, True)
            )
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached_foreground:
            user32.AttachThreadInput(current_thread, foreground_thread, False)
        if attached_target:
            user32.AttachThreadInput(current_thread, target_thread, False)

    deadline = time.monotonic() + max(0.05, timeout)
    while time.monotonic() < deadline:
        if is_foreground(hwnd):
            return True
        time.sleep(0.05)
    return False


def is_elevated() -> bool:
    """True when the current process token is elevated (administrator)."""

    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def click_client(
    hwnd: int,
    x: float,
    y: float,
    *,
    foreground_timeout: float = 1.0,
    hold: float = 0.10,
) -> bool:
    """Click at a client-relative coordinate after bringing *hwnd* forward.

    ``hold`` is the delay between mouse-down and mouse-up.  A short hold avoids
    a held press being delivered to a different control if the game switches
    screens immediately after the click.
    """

    if not user32.IsWindow(hwnd):
        raise OSError("window no longer exists")
    if not focus_window(hwnd, timeout=foreground_timeout):
        # Never send a click while another application owns the foreground:
        # the synthetic click could land on that application's own controls.
        logger.warning("无法将目标窗口切到前台，已跳过本次点击 (hwnd=%s)", hwnd)
        return False
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    screen_x = int(round(origin.x + x))
    screen_y = int(round(origin.y + y))

    user32.SetCursorPos(screen_x, screen_y)
    time.sleep(0.15)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
    time.sleep(max(0.0, hold))
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
    logger.debug("click client=(%.1f, %.1f) screen=(%d, %d)", x, y, screen_x, screen_y)
    return is_foreground(hwnd)


def move_cursor_client(hwnd: int, x: float, y: float) -> bool:
    """Move the mouse to a client-relative position without clicking."""

    if not user32.IsWindow(hwnd):
        raise OSError("window no longer exists")
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    screen_x = int(round(origin.x + x))
    screen_y = int(round(origin.y + y))
    return bool(user32.SetCursorPos(screen_x, screen_y))


def drag_client(
    hwnd: int,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    duration: float = 0.5,
    hold: float = 0.15,
    steps: int = 20,
    foreground_timeout: float = 1.0,
) -> bool:
    """Press, drag, and release the left mouse button inside *hwnd*.

    Coordinates are client-relative.  The input is deliberately split into
    multiple small moves so carousel controls recognize it as a swipe rather
    than a click.
    """

    if not user32.IsWindow(hwnd):
        raise OSError("window no longer exists")
    if not focus_window(hwnd, timeout=foreground_timeout):
        logger.warning("无法将目标窗口切到前台，已跳过滑动 (hwnd=%s)", hwnd)
        return False
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    start_x = int(round(origin.x + start[0]))
    start_y = int(round(origin.y + start[1]))
    end_x = int(round(origin.x + end[0]))
    end_y = int(round(origin.y + end[1]))

    user32.SetCursorPos(start_x, start_y)
    time.sleep(0.15)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
    try:
        time.sleep(max(0.0, hold))
        count = max(1, int(steps))
        for index in range(1, count + 1):
            fraction = index / count
            x = int(round(start_x + (end_x - start_x) * fraction))
            y = int(round(start_y + (end_y - start_y) * fraction))
            user32.SetCursorPos(x, y)
            time.sleep(max(0.0, duration) / count)
        time.sleep(0.1)
    finally:
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
    logger.debug(
        "drag client=(%.1f, %.1f)->(%.1f, %.1f)", start[0], start[1], end[0], end[1]
    )
    return is_foreground(hwnd)


def scroll_client(
    hwnd: int,
    x: float,
    y: float,
    notches: int,
    *,
    foreground_timeout: float = 1.0,
    interval: float = 0.08,
) -> bool:
    """Send vertical mouse-wheel ticks at client-relative *x*, *y*.

    Positive *notches* scroll down and negative notches scroll up.  The game
    menu lists use the wheel rather than the horizontal carousel.
    """

    if not user32.IsWindow(hwnd):
        raise OSError("window no longer exists")
    if not focus_window(hwnd, timeout=foreground_timeout):
        logger.warning("无法将目标窗口切到前台，已跳过滚动 (hwnd=%s)", hwnd)
        return False
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    screen_x = int(round(origin.x + x))
    screen_y = int(round(origin.y + y))
    user32.SetCursorPos(screen_x, screen_y)
    time.sleep(0.1)
    count = abs(int(notches))
    if count == 0:
        return is_foreground(hwnd)
    delta = -120 if notches > 0 else 120
    wheel_data = ctypes.c_uint(delta).value
    for _ in range(count):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, wheel_data, None)
        time.sleep(max(0.0, interval))
    logger.debug(
        "scroll client=(%.1f, %.1f) notches=%d screen=(%d, %d)",
        x,
        y,
        notches,
        screen_x,
        screen_y,
    )
    return is_foreground(hwnd)


def start_process(executable: str | os.PathLike[str], cwd: str | os.PathLike[str] | None = None):
    path = Path(executable)
    if not path.is_file():
        raise FileNotFoundError(f"找不到可执行文件: {path}")
    return subprocess.Popen(
        [str(path)],
        cwd=str(cwd) if cwd else str(path.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
        close_fds=True,
    )

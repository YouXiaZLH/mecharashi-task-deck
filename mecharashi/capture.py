"""Window screenshot helpers (PrintWindow with a screen-capture fallback)."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

import numpy as np
from PIL import Image, ImageGrab

from .win32 import ensure_dpi_awareness, get_window_info, user32, gdi32

logger = logging.getLogger(__name__)

ensure_dpi_awareness()

# GDI signatures ------------------------------------------------------------

user32.GetWindowDC.argtypes = [wintypes.HWND]
user32.GetWindowDC.restype = ctypes.c_void_p
user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.ReleaseDC.restype = ctypes.c_int
user32.PrintWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.GetDIBits.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


def _print_window_image(hwnd: int) -> Image.Image | None:
    """Ask DWM/Windows to draw the full window into a bitmap.

    This works well for the Unity client and avoids the DeepSeek/Harness or
    other windows getting in the way of state recognition.  Some Chromium/CEF
    surfaces (notably the game launcher) return an empty bitmap; the caller
    falls back to a real screen grab for those.
    """

    info = get_window_info(hwnd)
    width, height = info.width, info.height
    if width <= 0 or height <= 0:
        return None

    window_dc = user32.GetWindowDC(hwnd)
    if not window_dc:
        return None
    memory_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    if not memory_dc or not bitmap:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if memory_dc:
            gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(hwnd, window_dc)
        return None

    try:
        old_object = gdi32.SelectObject(memory_dc, bitmap)
        ok = user32.PrintWindow(hwnd, memory_dc, 2)  # PW_RENDERFULLCONTENT
        if not ok:
            logger.debug("PrintWindow returned 0 for hwnd=%s", hwnd)
            return None

        bitmap_info = BITMAPINFO()
        bitmap_info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bitmap_info.bmiHeader.biWidth = width
        bitmap_info.bmiHeader.biHeight = -height  # top-down
        bitmap_info.bmiHeader.biPlanes = 1
        bitmap_info.bmiHeader.biBitCount = 32
        bitmap_info.bmiHeader.biCompression = 0  # BI_RGB

        buffer = ctypes.create_string_buffer(width * height * 4)
        lines = gdi32.GetDIBits(
            memory_dc,
            bitmap,
            0,
            height,
            buffer,
            ctypes.byref(bitmap_info),
            0,
        )
        if lines != height:
            logger.debug("GetDIBits copied %s of %s lines", lines, height)
            return None
        image = Image.frombuffer(
            "RGBA", (width, height), buffer, "raw", "BGRA", 0, 1
        ).convert("RGB")
        return image
    finally:
        if "old_object" in locals() and old_object:
            gdi32.SelectObject(memory_dc, old_object)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(hwnd, window_dc)


def _crop_to_client(hwnd: int, image: Image.Image) -> Image.Image:
    info = get_window_info(hwnd)
    offset_x = info.client_origin[0] - info.rect[0]
    offset_y = info.client_origin[1] - info.rect[1]
    width, height = info.client_size
    if width <= 0 or height <= 0:
        return image
    # Clamp in case a non-client area is reported oddly by an unusual build.
    offsets = (
        max(0, offset_x),
        max(0, offset_y),
        max(0, offset_x) + width,
        max(0, offset_y) + height,
    )
    if (
        offsets[0] >= image.width
        or offsets[1] >= image.height
        or offsets[2] > image.width
        or offsets[3] > image.height
    ):
        raise OSError("client rectangle lies outside the captured window image")
    return image.crop(offsets)


def _screen_client_image(hwnd: int) -> Image.Image:
    info = get_window_info(hwnd)
    width, height = info.client_size
    if width <= 0 or height <= 0:
        raise OSError("window has an empty client area")
    left, top = info.client_origin
    return ImageGrab.grab(
        bbox=(left, top, left + width, top + height), all_screens=True
    ).convert("RGB")


def capture_client(hwnd: int, *, prefer: str = "auto") -> Image.Image:
    """Capture only the client area of *hwnd*.

    prefer='auto' tries PrintWindow first, then a visible-screen grab.
    prefer='printwindow' only uses PrintWindow.
    prefer='screen' is intended for CEF windows such as the launcher.
    """

    prefer = prefer.lower()
    if prefer not in {"auto", "printwindow", "screen"}:
        raise ValueError(f"unknown capture preference: {prefer}")

    if prefer in {"auto", "printwindow"}:
        try:
            window_image = _print_window_image(hwnd)
        except (OSError, ctypes.ArgumentError) as exc:
            logger.debug("PrintWindow capture failed for hwnd=%s: %s", hwnd, exc)
            window_image = None
        if window_image is not None:
            try:
                client_image = _crop_to_client(hwnd, window_image)
            except OSError as exc:
                logger.debug("could not crop PrintWindow image: %s", exc)
            else:
                # A uniform bitmap usually means the surface was not rendered
                # by PrintWindow.  The loading screen can be black, so only
                # treat identical pixels as suspicious and try the real screen.
                array = np.asarray(client_image)
                if not (array.size == 0 or int(array.min()) == int(array.max())):
                    return client_image
                logger.debug(
                    "PrintWindow returned a uniform image for hwnd=%s; trying screen",
                    hwnd,
                )
        if prefer == "printwindow":
            raise RuntimeError("PrintWindow 无法获取游戏画面")

    return _screen_client_image(hwnd)


def capture_screen_region(
    left: int, top: int, width: int, height: int
) -> Image.Image:
    return ImageGrab.grab(
        bbox=(left, top, left + width, top + height), all_screens=True
    ).convert("RGB")

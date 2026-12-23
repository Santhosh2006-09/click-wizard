"""The few Windows calls that tkinter does not cover."""

import ctypes
import threading
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]

GA_ROOT = 2
GWL_EXSTYLE = -20
WS_EX_CLICK_THROUGH = 0x20 | 0x80000 | 0x08000000  # transparent, layered, no-activate
WDA_EXCLUDEFROMCAPTURE = 0x11
CTRL_ALT_NOREPEAT = 0x4003
WM_HOTKEY = 0x0312


def use_real_pixels():
    """Stop Windows from scaling coordinates, so boxes match the screenshot."""
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)


def _handle(window):
    window.update_idletasks()
    return user32.GetAncestor(window.winfo_id(), GA_ROOT)


def hide_from_screenshots(window) -> bool:
    return bool(user32.SetWindowDisplayAffinity(_handle(window), WDA_EXCLUDEFROMCAPTURE))


def make_click_through(window):
    handle = _handle(window)
    style = user32.GetWindowLongW(handle, GWL_EXSTYLE)
    user32.SetWindowLongW(handle, GWL_EXSTYLE, style | WS_EX_CLICK_THROUGH)


def listen_for_hotkey(callback, unavailable):
    """Call back on Ctrl+Alt+N from any app, without taking focus from it."""

    def loop():
        if not user32.RegisterHotKey(None, 1, CTRL_ALT_NOREPEAT, ord("N")):
            unavailable()  # another program already uses it
            return
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                callback()

    threading.Thread(target=loop, daemon=True).start()

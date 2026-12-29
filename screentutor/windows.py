"""The few Windows calls that tkinter does not cover."""

import ctypes
import os
import threading
from contextlib import contextmanager
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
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


# Mouse and keyboard input. The tag marks events as ours, not the user's.
INPUT_TAG = 0x53545554
MOVE, ABSOLUTE = 0x0001, 0x8000
BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
WHEEL, SIDE_WHEEL = 0x0800, 0x1000
KEY_EXTENDED, KEY_UP, KEY_UNICODE = 0x0001, 0x0002, 0x0004
SM_SWAPBUTTON = 23

KEYS = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "enter": 0x0D, "tab": 0x09, "esc": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24,
    "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27,
    "down": 0x28, **{f"f{n}": 0x6F + n for n in range(1, 13)},
    **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
}
EXTENDED = {"delete", "insert", "home", "end", "pageup", "pagedown", "left", "up", "right", "down"}


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Union(ctypes.Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]


def mouse_input(flags, x=0, y=0, data=0, tag=INPUT_TAG):
    return Input(0, _Union(mouse=_Mouse(x, y, data & 0xFFFFFFFF, flags, 0, tag)))


def key_input(name, up=False, tag=INPUT_TAG):
    flags = (KEY_UP if up else 0) | (KEY_EXTENDED if name in EXTENDED else 0)
    return Input(1, _Union(key=_Key(KEYS[name], 0, flags, 0, tag)))


def text_input(unit, up=False):
    return Input(1, _Union(key=_Key(0, unit, KEY_UNICODE | (KEY_UP if up else 0), 0, INPUT_TAG)))


def send(*events) -> bool:
    batch = (Input * len(events))(*events)
    return user32.SendInput(len(events), batch, ctypes.sizeof(Input)) == len(events)


def screen_size():
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def cursor():
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def buttons_swapped():
    return bool(user32.GetSystemMetrics(SM_SWAPBUTTON))


def bring_back(window):
    """Return the keyboard to a window after the user answered a question."""
    user32.SetForegroundWindow(wintypes.HWND(window))


def is_minimised(window) -> bool:
    return bool(user32.IsIconic(wintypes.HWND(window)))


def restore(window):
    """Un-minimise a window without giving it the keyboard."""
    user32.ShowWindow(wintypes.HWND(window), 4)


def show(window) -> bool:
    """Bring a window to the front, even from the background. True if it worked."""
    handle = wintypes.HWND(window)
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)  # restore
    if user32.SetForegroundWindow(handle) and user32.GetForegroundWindow() == window:
        return True
    # Windows refuses while the user is busy in another window, unless we sent the latest input. This one does nothing.
    nothing = mouse_input(0)
    user32.SendInput(1, ctypes.byref(nothing), ctypes.sizeof(Input))
    if user32.SetForegroundWindow(handle) and user32.GetForegroundWindow() == window:
        return True
    ours = kernel32.GetCurrentThreadId()
    front = user32.GetWindowThreadProcessId(wintypes.HWND(user32.GetForegroundWindow()), None)
    user32.AttachThreadInput(ours, front, True)
    try:
        user32.BringWindowToTop(handle)
        user32.SetForegroundWindow(handle)
    finally:
        user32.AttachThreadInput(ours, front, False)
    return user32.GetForegroundWindow() == window


def move_off(handle, points, margin=12):
    """Move one of our windows to a corner where it covers none of these points."""
    area, box = wintypes.RECT(), wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
    user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(box))
    width, height = box.right - box.left, box.bottom - box.top

    def covers(left, top):
        return any(left <= x < left + width and top <= y < top + height for x, y in points)

    if not covers(box.left, box.top):
        return
    right, bottom = area.right - margin - width, area.bottom - margin - height
    for left, top in ((right, area.top + margin), (right, bottom), (area.left + margin, bottom),
                      (area.left + margin, area.top + margin)):
        if not covers(left, top):
            user32.SetWindowPos(wintypes.HWND(handle), None, left, top, 0, 0, 0x0015)
            return


def work_area():
    """The screen without the taskbar, as left, top, right, bottom."""
    area = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
    return area.left, area.top, area.right, area.bottom


@contextmanager
def keep_front():
    """Windows brings a program's first window to the front, even a hidden one. Give the front back to the user."""
    front = user32.GetForegroundWindow()
    try:
        yield
    finally:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(user32.GetForegroundWindow()), ctypes.byref(owner))
        if front and owner.value == os.getpid():
            bring_back(front)


def never_activate(window):
    """Clicks work, but the window does not take the keyboard or appear in the taskbar."""
    handle = _handle(window)
    style = user32.GetWindowLongW(handle, GWL_EXSTYLE)
    user32.SetWindowLongW(handle, GWL_EXSTYLE, style | 0x08000000 | 0x80)


def round_corners(window):
    """Windows 11 only. Older versions ignore it."""
    choice = ctypes.c_int(2)
    ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(wintypes.HWND(_handle(window)), 33, ctypes.byref(choice), 4)


def set_name(widget, name):
    user32.SetWindowTextW(wintypes.HWND(widget.winfo_id()), name)


def keep_on_screen(window, margin=12):
    """Move a window up or left if it has grown past the usable part of the screen."""
    area, box = wintypes.RECT(), wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)  # screen without the taskbar
    handle = wintypes.HWND(_handle(window))
    user32.GetWindowRect(handle, ctypes.byref(box))
    x = max(area.left, min(box.left, area.right - margin - (box.right - box.left)))
    y = max(area.top, min(box.top, area.bottom - margin - (box.bottom - box.top)))
    if (x, y) != (box.left, box.top):
        user32.SetWindowPos(handle, None, x, y, 0, 0, 0x0015)  # same size, order and focus


def exists(window):
    return bool(user32.IsWindow(wintypes.HWND(window)))

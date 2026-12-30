"""The icon near the clock and the hold-to-talk keys. Both live on one thread of their own."""

import ctypes
import io
import os
import tempfile
import threading
import time
from ctypes import wintypes

from . import NAME
from .look import pointer
from .popup import TALK_KEYS
from .windows import CTRL_ALT_NOREPEAT, WM_HOTKEY, kernel32, user32

CTRL, ALT, V = 0x11, 0x12, 0x56
MOST_SECONDS, LEAST_SECONDS = 60, 0.4
WM_DESTROY, WM_CLOSE, WM_REFRESH, WM_ICON = 0x0002, 0x0010, 0x8001, 0x8002
WM_OPEN, WM_LEAVE = 0x8003, 0x8004
LEFT_UP, RIGHT_UP = 0x0202, 0x0205
COLOURS = {"ready": "#5c636b", "listening": "#b3261e", "working": "#e8590c", "asking": "#1c5fb0"}
LISTEN = f'Listen for "{NAME}"'
MENU = ("Open window", "New task", "Undo file changes", "Stop", LISTEN, "Quit")
WINDOW_CLASS = "ScreenTutorTray"

shell32, winmm = ctypes.WinDLL("shell32"), ctypes.WinDLL("winmm")
WindowProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE,
                                   ctypes.c_void_p]
user32.CreateIconFromResourceEx.restype = wintypes.HICON
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, *[ctypes.c_int] * 3, wintypes.HWND, ctypes.c_void_p]
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]


class _WindowClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", WindowProc), ("extra", ctypes.c_int), ("more", ctypes.c_int),
                ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE),
                ("brush", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


class _Icon(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT),
                ("message", wintypes.UINT), ("icon", wintypes.HICON), ("tip", wintypes.WCHAR * 128),
                ("state", wintypes.DWORD), ("mask", wintypes.DWORD), ("info", wintypes.WCHAR * 256),
                ("version", wintypes.UINT), ("title", wintypes.WCHAR * 64), ("info_flags", wintypes.DWORD),
                ("guid", ctypes.c_byte * 16), ("balloon", wintypes.HICON)]


def _draw(colour):
    out = io.BytesIO()
    pointer(colour).save(out, "PNG")
    data = out.getvalue()
    return user32.CreateIconFromResourceEx(data, len(data), True, 0x00030000, 32, 32, 0)


class MicrophoneError(Exception):
    pass


def _sound(command):
    if winmm.mciSendStringW(command, None, 0, None):
        raise MicrophoneError("No microphone was found, or Windows is not letting apps use it.")


class Recording:
    """Start, finish and drop must run on the same thread."""

    def __init__(self):
        _sound("open new type waveaudio alias screentutor")
        try:
            _sound("set screentutor time format ms bitspersample 16 channels 1 samplespersec 16000 "
                   "bytespersec 32000 alignment 2")
            _sound("record screentutor")
        except MicrophoneError:
            self.drop()
            raise

    def finish(self) -> str:
        """Save the sound to a temporary file, which the caller deletes."""
        handle, path = tempfile.mkstemp(".wav", "screentutor-")
        os.close(handle)
        os.unlink(path)
        try:
            _sound("stop screentutor")
            _sound(f'save screentutor "{path}"')
        finally:
            self.drop()
        return path

    def drop(self):
        winmm.mciSendStringW("close screentutor", None, 0, None)


def tell_running(message) -> bool:
    """Ask the copy already running to open its window or quit. False if none is."""
    window = user32.FindWindowW(WINDOW_CLASS, None)
    if window:
        user32.AllowSetForegroundWindow(-1)  # so that its window can come to the front
        user32.PostMessageW(window, message, 0, 0)
    return bool(window)


class Tray(threading.Thread):
    """`post` gets ("listening",), ("recorded", path), ("problem", text) or ("menu", name), from this thread."""

    def __init__(self, post, record=Recording):
        super().__init__(daemon=True)
        self.post, self.record = post, record
        self.state, self.tip = "ready", ""
        self.window = None
        self.listening = False  # shows a tick in the menu
        self.ready = threading.Event()

    def set(self, state, tip):
        if (state, tip) != (self.state, self.tip):
            self.state, self.tip = state, tip
            self._tell(WM_REFRESH)

    def close(self):
        self._tell(WM_CLOSE)
        self.join(2)

    def _tell(self, message):
        if self.window:
            user32.PostMessageW(self.window, message, 0, 0)

    def run(self):
        self.proc = WindowProc(self._handle)  # kept alive, since Windows calls it later
        module = kernel32.GetModuleHandleW(None)
        kind = _WindowClass(proc=self.proc, instance=module, name=WINDOW_CLASS)
        user32.RegisterClassW(ctypes.byref(kind))
        self.window = user32.CreateWindowExW(0, WINDOW_CLASS, NAME, 0, 0, 0, 0, 0, None, None,
                                             module, None)
        self.restarted = user32.RegisterWindowMessageW("TaskbarCreated")  # Explorer lost its icons
        self.icons = {state: _draw(colour) for state, colour in COLOURS.items()}
        self._show(0)
        talks = user32.RegisterHotKey(None, 3, CTRL_ALT_NOREPEAT, V)
        if not talks:
            self.post("problem", f"Another program uses {TALK_KEYS}, so hold-to-talk is off.")
        self.ready.set()
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                self._talk()
            else:
                user32.DispatchMessageW(ctypes.byref(message))
        if talks:
            user32.UnregisterHotKey(None, 3)
        for icon in self.icons.values():
            user32.DestroyIcon(icon)
        user32.UnregisterClassW(WINDOW_CLASS, wintypes.HINSTANCE(module))

    def _show(self, action):
        """0 adds the icon, 1 changes it and 2 removes it."""
        icon = _Icon(size=ctypes.sizeof(_Icon), window=self.window, id=1, flags=1 | 2 | 4, message=WM_ICON,
                     icon=self.icons[self.state], tip=(self.tip or NAME)[:127])
        shell32.Shell_NotifyIconW(action, ctypes.byref(icon))

    def _handle(self, window, message, wparam, lparam):
        if message == WM_ICON:
            if lparam & 0xFFFF == LEFT_UP:
                self.post("menu", MENU[0])
            elif lparam & 0xFFFF == RIGHT_UP:
                self._menu()
            return 0
        if message == WM_REFRESH:
            self._show(1)
            return 0
        if message in (WM_OPEN, WM_LEAVE):  # sent by tell_running
            self.post("menu", MENU[0] if message == WM_OPEN else MENU[-1])
            return 0
        if message == getattr(self, "restarted", None):
            self._show(0)
            return 0
        if message == WM_DESTROY:
            self._show(2)
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(window, message, wparam, lparam)

    def _menu(self):
        menu = user32.CreatePopupMenu()
        for number, name in enumerate(MENU, 1):
            user32.AppendMenuW(menu, 0x0008 if name == LISTEN and self.listening else 0, number, name)
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.SetForegroundWindow(self.window)  # so that clicking elsewhere closes the menu
        chosen = user32.TrackPopupMenu(menu, 0x0100 | 0x0080 | 0x0020, point.x, point.y, 0, self.window, None)
        user32.DestroyMenu(menu)
        if chosen:
            self.post("menu", MENU[chosen - 1])

    def _talk(self):
        """Record for as long as the keys are held."""
        try:
            recording = self.record()
            self.post("listening")
            begun = time.monotonic()
            while (all(user32.GetAsyncKeyState(key) & 0x8000 for key in (CTRL, ALT, V))
                   and time.monotonic() - begun < MOST_SECONDS):
                time.sleep(0.02)
            if time.monotonic() - begun < LEAST_SECONDS:
                recording.drop()
                self.post("problem", f"Hold {TALK_KEYS} while you speak, then let go.")
                return
            time.sleep(0.15)  # the last word often ends just after the keys are let go
            self.post("recorded", recording.finish())
        except MicrophoneError as error:
            self.post("problem", str(error))

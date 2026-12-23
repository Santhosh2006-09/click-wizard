"""Notices the Stop shortcut and the user's own mouse and keyboard input."""

import ctypes
import threading
import time
from ctypes import wintypes

from .windows import INPUT_TAG, WM_HOTKEY, user32

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
HookProc = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HookProc, wintypes.HINSTANCE, wintypes.DWORD]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_QUIT = 0x0012
CTRL_ALT_NOREPEAT = 0x4003


class MouseEvent(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class KeyEvent(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class WatchError(Exception):
    """The safety controls could not start, so no task may run."""


class Watch:
    """Runs while a task runs. Use it as a context manager."""

    def __init__(self, control):
        self.control = control
        self.seen = 0  # how many of our own events came past
        self._ready = threading.Event()
        self._error = ""
        self._thread_id = 0
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        self._thread.start()
        self._ready.wait(3)
        if self._error or not self._ready.is_set():
            raise WatchError(self._error or "The safety controls did not start.")
        return self

    def __exit__(self, *_exc):
        user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(2)

    def confirm_seen(self, count, timeout=0.4):
        """True once our own events have passed, which proves the watcher works."""
        end = time.monotonic() + timeout
        while self.seen < count:
            if time.monotonic() > end:
                return False
            time.sleep(0.001)
        return True

    def _hook(self, struct):
        def callback(code, wparam, lparam):
            if code == 0:
                if ctypes.cast(lparam, ctypes.POINTER(struct)).contents.extra == INPUT_TAG:
                    self.seen += 1
                else:
                    self.control.user_input()
            return user32.CallNextHookEx(None, code, wparam, lparam)

        return HookProc(callback)

    def _run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        module = kernel32.GetModuleHandleW(None)
        callbacks = self._hook(KeyEvent), self._hook(MouseEvent)
        hooks = [user32.SetWindowsHookExW(kind, proc, module, 0)
                 for kind, proc in zip((WH_KEYBOARD_LL, WH_MOUSE_LL), callbacks)]
        hotkey = user32.RegisterHotKey(None, 2, CTRL_ALT_NOREPEAT, ord("Q"))
        try:
            if not hotkey:
                self._error = "Another program uses Ctrl+Alt+Q, so Stop would not work."
            elif not all(hooks):
                self._error = "Windows did not allow the takeover check."
            message = wintypes.MSG()
            user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the queue
            self._ready.set()
            while not self._error and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY:
                    self.control.stop("You pressed Ctrl+Alt+Q.")
        finally:
            for hook in filter(None, hooks):
                user32.UnhookWindowsHookEx(hook)
            if hotkey:
                user32.UnregisterHotKey(None, 2)
            if not self._error:
                self.control.stop("The safety controls ended.")

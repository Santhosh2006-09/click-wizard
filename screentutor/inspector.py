"""Asks Windows which app and control are at a point or have the keyboard."""

import ctypes
import os
import sys
import threading
from _ctypes import COMError
from ctypes import wintypes

from .policy import Target
from .windows import GA_ROOT, user32

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
user32.WindowFromPoint.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]

QUERY_LIMITED, TOKEN_QUERY, TOKEN_ELEVATION = 0x1000, 0x0008, 20
CONTROL_KINDS = {
    50000: "button", 50002: "check box", 50003: "combo box", 50004: "edit", 50005: "hyperlink",
    50006: "image", 50007: "list item", 50008: "list", 50009: "menu", 50010: "menu bar",
    50011: "menu item", 50012: "progress bar", 50013: "radio button", 50014: "scroll bar",
    50015: "slider", 50016: "spinner", 50017: "status bar", 50018: "tab", 50019: "tab item",
    50020: "text", 50021: "tool bar", 50023: "tree", 50024: "tree item", 50026: "group",
    50028: "data grid", 50029: "data item", 50030: "document", 50031: "split button",
    50034: "header", 50035: "header item", 50036: "table", 50037: "title bar",
}
# A button often holds a separate label or picture; the button is what gets pressed.
PRESSABLE = {"button", "check box", "hyperlink", "list item", "menu item", "radio button",
             "split button", "tab item", "tree item"}
_local = threading.local()


def _automation():
    if not hasattr(_local, "automation"):
        if "comtypes" not in sys.modules:
            sys.coinit_flags = 0  # multithreaded, as Windows advises for this
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(0)
        except OSError:
            pass  # this thread already has COM
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as client

        automation = comtypes.client.CreateObject(client.CUIAutomation8, interface=client.IUIAutomation2)
        automation.ConnectionTimeout = automation.TransactionTimeout = 1000
        _local.client, _local.automation = client, automation
    return _local.automation, _local.client


def _process(pid):
    """Program name, and whether it runs as administrator. Unknown counts as yes."""
    handle = kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not handle:
        return "", True
    token = wintypes.HANDLE()
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
        elevated = wintypes.DWORD(1)
        if advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
            advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(elevated), 4,
                                         ctypes.byref(wintypes.DWORD()))
        return os.path.basename(path.value).lower(), bool(elevated.value)
    finally:
        if token:
            kernel32.CloseHandle(token)
        kernel32.CloseHandle(handle)


def _describe(window, find_element):
    window = user32.GetAncestor(window, GA_ROOT) if window else None
    if not window:
        return Target()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    title, window_class = (ctypes.create_unicode_buffer(256) for _ in range(2))
    user32.GetWindowTextW(window, title, 256)
    user32.GetClassNameW(window, window_class, 256)
    app, elevated = _process(pid.value)
    if app == "applicationframehost.exe":  # Settings, Calculator and similar apps share this frame
        inner = _framed_process(window, pid.value)
        if inner:
            app, elevated = _process(inner)
    name = kind = ""
    password = False
    if find_element and pid.value != os.getpid():  # asking our own window about itself can hang
        name, kind, password = _control(find_element)
    return Target(pid.value, app, window, title.value, window_class.value, name, kind, password, elevated)


def _framed_process(frame, frame_pid):
    found = []
    visitor = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(child, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(child, ctypes.byref(pid))
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(child, name, 64)
        if name.value == "Windows.UI.Core.CoreWindow" and pid.value != frame_pid:
            found.append(pid.value)
        return not found

    user32.EnumChildWindows(wintypes.HWND(frame), visitor(visit), 0)
    return found[0] if found else 0


def _hidden(window):
    """Windows keeps some closed apps as visible windows that are never drawn."""
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(wintypes.HWND(window), 14, ctypes.byref(cloaked), 4)
    return bool(cloaked.value)


def _control(find_element):
    try:
        automation, client = _automation()
        element = find_element(automation, client)
        name = element.CurrentName or ""
        kind = CONTROL_KINDS.get(element.CurrentControlType, "")
        password = bool(element.CurrentIsPassword)
        parent = element
        for _ in range(3):
            if kind in PRESSABLE or kind in ("edit", "document", "data item"):
                break
            parent = automation.ControlViewWalker.GetParentElement(parent)
            if not parent:
                break
            password = password or bool(parent.CurrentIsPassword)
            parent_kind = CONTROL_KINDS.get(parent.CurrentControlType, "")
            if parent_kind in PRESSABLE:
                name = " ".join(dict.fromkeys(filter(None, (parent.CurrentName, name))))
                kind = parent_kind
        return name, kind, password
    except (COMError, OSError, ValueError):  # the app is busy, closing or unreadable
        return "", "", False


MAX_WINDOW_TEXT = 20_000
READABLE = {"text", "edit", "document", "button", "check box", "hyperlink", "list item", "menu item",
            "radio button", "tab item", "tree item", "data item", "header item"}


def window_text(window) -> str:
    """Text of the controls in a window that are on screen, without password boxes."""
    try:
        automation, client = _automation()
        wanted = automation.CreateCacheRequest()
        for detail in (30003, 30005, 30019, 30022):  # kind, name, is password, is off screen
            wanted.AddProperty(detail)
        root = automation.ElementFromHandle(wintypes.HWND(window))
        found = root.FindAllBuildCache(4, automation.ControlViewCondition, wanted)
        lines, size = [], 0
        for i in range(min(found.Length, 3000)):
            element = found.GetElement(i)
            kind = CONTROL_KINDS.get(element.CachedControlType, "")
            if element.CachedIsPassword or element.CachedIsOffscreen or kind not in READABLE:
                continue
            text = (_document_text(element, client) if kind in ("edit", "document") else "") or element.CachedName
            text = (text or "").strip()
            if text and (not lines or text != lines[-1]):
                lines.append(text)
                size += len(text)
            if size > MAX_WINDOW_TEXT:
                break
        return "\n".join(lines)[:MAX_WINDOW_TEXT]
    except (COMError, OSError, ValueError):
        return ""


def _document_text(element, client):
    try:
        pattern = element.GetCurrentPattern(10014)
        return pattern.QueryInterface(client.IUIAutomationTextPattern).DocumentRange.GetText(MAX_WINDOW_TEXT)
    except (COMError, OSError, ValueError):
        return ""


def describe_window(window) -> Target:
    return _describe(window, None)


def at_point(x, y) -> Target:
    return _describe(user32.WindowFromPoint(wintypes.POINT(x, y)),
                     lambda automation, client: automation.ElementFromPoint(client.tagPOINT(x, y)))


def at_focus() -> Target:
    return _describe(user32.GetForegroundWindow(),
                     lambda automation, _client: automation.GetFocusedElement())


def foreground():
    window = user32.GetForegroundWindow()
    return user32.GetAncestor(window, GA_ROOT) if window else 0


def open_windows(app=None) -> list[Target]:
    """Visible windows, of one program or all, front to back. Leaves out our own."""
    found = []
    visitor = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(window, _):
        if user32.IsWindowVisible(wintypes.HWND(window)) and user32.GetWindowTextLengthW(wintypes.HWND(window)):
            target = _describe(window, None)
            if (app in (None, target.app) and target.window == window and target.pid != os.getpid()
                    and not _hidden(window)):
                found.append(target)
        return True

    user32.EnumWindows(visitor(visit), 0)
    return found

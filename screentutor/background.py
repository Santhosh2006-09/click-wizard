"""Uses apps through Windows' accessibility interface, without the mouse, keyboard or screen."""

import ctypes
import os
import re
import time
from _ctypes import COMError
from ctypes import wintypes

from PIL import Image

from . import inspector, windows
from .apps import FRAME
from .driver import MAX_TEXT, Refused
from .files import _tool
from .policy import Action

MAX_CONTROLS = 300
MAX_LABEL = 200
MAX_CHANGES = 60
MAX_PRESSES = 30
MAX_LINK = 500
PICTURE_SIZE = 1400
SETTLE_SECONDS = 0.25
FAR_LEFT = -20000  # past the edge of any screen; the window still draws itself there
STAY, NO_SIZE, NO_FOCUS, BOTTOM = 0x0004, 0x0001, 0x0010, 1

# What we ask Windows about every control, in one call.
RUNTIME_ID, KIND, NAME, ENABLED, PASSWORD = 30000, 30003, 30005, 30010, 30019
CAN_EXPAND, CAN_INVOKE, CAN_SELECT, CAN_TOGGLE, CAN_SET = 30028, 30031, 30036, 30041, 30043
VALUE, READ_ONLY, SELECTED, TOGGLED = 30045, 30046, 30079, 30086
DETAILS = (RUNTIME_ID, KIND, NAME, ENABLED, PASSWORD, CAN_EXPAND, CAN_INVOKE, CAN_SELECT, CAN_TOGGLE, CAN_SET,
           VALUE, READ_ONLY, SELECTED, TOGGLED)
PICKED = {"tab item", "list item", "tree item", "data item", "radio button"}  # selecting comes before opening
TIMED_OUT = -2146233083  # the app did not answer yet, often because it opened a dialog

user32, gdi32 = windows.user32, ctypes.WinDLL("gdi32")
user32.GetWindowDC.restype = gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.restype = gdi32.SelectObject.restype = ctypes.c_void_p


def ways(control) -> list[str]:
    """How to press a control, best first. `control` maps the numbers above to values."""
    can = [name for name, detail in (("toggle", CAN_TOGGLE), ("select", CAN_SELECT), ("invoke", CAN_INVOKE),
                                     ("expand", CAN_EXPAND)) if control.get(detail)]
    if inspector.CONTROL_KINDS.get(control.get(KIND)) in PICKED:
        can.sort(key=lambda name: name != "select")
    return can


def label(control) -> str:
    """One control as a line for the AI, or an empty string when there is nothing to say."""
    kind = inspector.CONTROL_KINDS.get(control.get(KIND), "")
    name = " ".join((control.get(NAME) or "").split())[:MAX_LABEL]
    if control.get(PASSWORD):
        return f'{kind} "{name}" (password, off limits)'
    fillable = control.get(CAN_SET) and not control.get(READ_ONLY)
    useful = ways(control) or fillable
    value = " ".join(str(control.get(VALUE) or "").split())[:MAX_LABEL] if control.get(CAN_SET) else ""
    if not (name or value or fillable) or not (useful or kind in inspector.READABLE):
        return ""
    line = f'{kind or "control"} "{name}"'
    if value and value != name:
        line += f' = "{value}"'
    marks = [text for text, on in (("on", control.get(CAN_TOGGLE) and control.get(TOGGLED) == 1),
                                   ("selected", control.get(CAN_SELECT) and control.get(SELECTED)),
                                   ("disabled", control.get(ENABLED) is False),
                                   ("can be filled", fillable)) if on]
    return line + (f" ({', '.join(marks)})" if marks else "")


def changes(before: dict, after: dict) -> str:
    """What is different between two lists of id -> line."""
    new = [f"[{i}] {line}" for i, line in after.items() if before.get(i) != line]
    gone = sum(i not in after for i in before)
    if not new and not gone:
        return "Nothing visible changed."
    text = "\n".join(new[:MAX_CHANGES])
    if len(new) > MAX_CHANGES:
        text += f"\n...and {len(new) - MAX_CHANGES} more. Use look_at_window."
    return f"Changed:\n{text}" + (f"\n{gone} controls are gone." if gone else "")


class Background:
    """Kept for a whole conversation, so window and control numbers stay the same."""

    def __init__(self, allow_mouse=lambda _reason: False, approve=lambda _question: False):
        self.driver = None  # set for each command
        self.allow_mouse, self.approve = allow_mouse, approve
        self.windows = []  # handles; the AI's number is the place in this list, from 1
        self.controls = {}  # id -> (element, window)
        self.ids = {}  # (window, Windows' own id) -> id
        self.seen = {}  # window -> {id: line}
        self.moved = {}  # window -> (left, top, was minimised)

    # Windows

    def number(self, handle) -> int:
        if handle not in self.windows:
            self.windows.append(handle)
        return self.windows.index(handle) + 1

    def _window(self, number):
        if not 1 <= number <= len(self.windows) or not windows.exists(self.windows[number - 1]):
            raise Refused(f"There is no window {number}. Use open_app.")
        handle = self.windows[number - 1]
        target = inspector.describe_window(handle)
        self.driver.control.check()
        if windows.is_minimised(handle):  # such as by Win+D; a Store app then hides which app it is
            self.tuck_away(handle)
            end = time.monotonic() + 2
            while (target := inspector.describe_window(handle)).app == FRAME and time.monotonic() < end:
                self.driver.control.sleep(0.05)
        self.driver.use_app(target)
        return target

    def present(self, target, found, started, front) -> str:
        """Called once an app is open. Keeps it out of the user's way."""
        if started or windows.is_minimised(target.window):
            self.tuck_away(target.window)
        if started:
            self._keep_front(front)
        others = [f'{self.number(w.window)}: "{w.title}"' for w in found if w.window != target.window][:5]
        return self.look_at_window(self.number(target.window)) + (
            f"\nOther windows of this app: {', '.join(others)}" if others else "")

    def tuck_away(self, handle):
        window, box = wintypes.HWND(handle), wintypes.RECT()
        minimised = windows.is_minimised(handle)
        if minimised:
            windows.restore(handle)
        user32.GetWindowRect(window, ctypes.byref(box))
        self.moved.setdefault(handle, (box.left, box.top, minimised))
        user32.SetWindowPos(window, wintypes.HWND(BOTTOM), FAR_LEFT, box.top, 0, 0, NO_SIZE | NO_FOCUS)

    def _keep_front(self, front):
        """A new app takes the keyboard for a moment. Give it back to what the user was using."""
        end = time.monotonic() + 0.8
        while front and time.monotonic() < end:
            if inspector.foreground() != front:
                windows.show(front)
            self.driver.control.sleep(0.05)

    def _put_back(self, handle):
        left, top, minimised = self.moved.pop(handle)
        if windows.exists(handle):
            window = wintypes.HWND(handle)
            user32.SetWindowPos(window, wintypes.HWND(BOTTOM), left, top, 0, 0, NO_SIZE | NO_FOCUS)
            if minimised:
                user32.ShowWindow(window, 7)  # minimise without changing the active window

    def settle(self):
        """Return every window to where it was, behind the others."""
        for handle in list(self.moved):
            self._put_back(handle)

    # Reading

    def _scan(self, handle) -> dict:
        """The controls of a window as id -> line, remembering each one for later."""
        try:
            automation, _client = inspector._automation()
            wanted = automation.CreateCacheRequest()
            for detail in DETAILS:
                wanted.AddProperty(detail)
            root = automation.ElementFromHandle(wintypes.HWND(handle))
            found = root.FindAllBuildCache(4, automation.ControlViewCondition, wanted)
            lines, total = {}, found.Length
            for i in range(min(total, 3000)):
                element = found.GetElement(i)
                control = {detail: element.GetCachedPropertyValue(detail) for detail in DETAILS}
                line = label(control)
                if not line:
                    continue
                key = (handle, tuple(control[RUNTIME_ID] or (i,)))
                known = self.ids.setdefault(key, len(self.ids) + 1)
                self.controls[known] = (element, handle)
                lines[known] = line
        except (COMError, OSError, ValueError):
            raise Refused("That app did not answer. Wait a moment and look again.") from None
        return lines

    def look_at_window(self, window) -> str:
        target = self._window(window)
        lines = self.seen[target.window] = self._scan(target.window)
        shown = [f"[{i}] {line}" for i, line in list(lines.items())[:MAX_CONTROLS]]
        more = f"\n...and {len(lines) - MAX_CONTROLS} more, not shown" if len(lines) > MAX_CONTROLS else ""
        empty = "This app does not describe its controls. Try picture_of_window."
        return f'Window {window}: "{target.title}"\n' + ("\n".join(shown) or empty) + more

    def picture_of_window(self, window):
        from .agent import picture_block

        target = self._window(window)
        if user32.IsHungAppWindow(wintypes.HWND(target.window)):
            raise Refused("That app is not responding.")
        return [{"type": "text", "text": f'Window {window}: "{target.title}"'},
                picture_block(photograph(target.window))]

    # Acting

    def _control(self, control):
        if control not in self.controls:
            raise Refused(f"There is no control {control}. Use look_at_window.")
        element, handle = self.controls[control]
        self._window(self.number(handle))
        return element, handle

    def _authorise(self, action, element, handle):
        """The same rules and questions as for a real click or typing."""
        def look():
            try:
                if not element.CurrentIsEnabled:
                    raise Refused("That control is disabled.")
                return inspector._describe(handle, lambda _automation, _client: element)
            except (COMError, OSError):
                raise Refused("That control is gone. Look at the window again.") from None

        target = self.driver._allow(action, look)
        if look() != target:
            raise Refused("The control changed just before it was used.")
        self.driver.on_action(action, target)
        return target

    def _after(self, handle, before_windows, front) -> str:
        """What the last action changed, so the AI does not need to look again."""
        self.driver.control.sleep(SETTLE_SECONDS)
        text, app = [], inspector.describe_window(handle).app
        if windows.exists(handle) and user32.IsWindowVisible(wintypes.HWND(handle)):
            before = self.seen.get(handle, {})
            self.seen[handle] = self._scan(handle)
            text.append(changes(before, self.seen[handle]))
        else:
            text.append("That window closed.")
        for new in inspector.open_windows():
            if new.window not in before_windows and new.app in self.driver.allowed:
                if handle in self.moved:
                    self.tuck_away(new.window)
                text.append("A new window opened.\n" + self.look_at_window(self.number(new.window)))
        now = inspector.foreground()
        if now != front and inspector.describe_window(now).app == app and windows.exists(front):
            windows.show(front)  # the app came forward by itself
        return "\n".join(text)

    def press(self, controls) -> str:
        if not 1 <= len(controls) <= MAX_PRESSES:
            raise Refused(f"Press 1 to {MAX_PRESSES} controls at a time.")
        before, front = {w.window for w in inspector.open_windows()}, inspector.foreground()
        handle, busy = 0, False
        for done, number in enumerate(controls):
            try:
                element, place = self._control(number)
                if handle and place != handle:
                    raise Refused("Press controls of one window at a time.")
                handle = place
                busy = self._press(element, handle)
            except Refused as reason:
                if not done:
                    raise
                raise Refused(f"The first {done} were pressed, then: {reason}") from reason
            self.driver.control.sleep(0.03)
        return ("Pressed, but the app is still busy. " if busy else "") + self._after(handle, before, front)

    def _find(self, window, name) -> int:
        """The number of a control in the last list of a window, from its name or from "[12]"."""
        lines = self.seen.get(self._window(window).window, {})
        if (number := re.fullmatch(r"\s*\[(\d+)\]\s*", name)) and int(number[1]) in lines:
            return int(number[1])
        wanted = " ".join(name.split()).casefold()
        named = {i: line for i, line in lines.items() if (part := re.match(r'[^"]*"(.*?)"(?= = "| \(|$)', line))
                 and part[1].casefold() == wanted}
        usable = {i: line for i, line in named.items()
                  if (element := self.controls.get(i)) and self._usable(element[0])}
        if len(usable) == 1:
            return next(iter(usable))
        if usable:
            choices = "\n".join(f"[{i}] {line}" for i, line in list(usable.items())[:10])
            raise Refused(f'More than one control is called "{name}". Send the number in brackets instead:\n{choices}')
        raise Refused(f'Window {window} has no "{name}" to use. Copy a name exactly from the list.')

    @staticmethod
    def _usable(element) -> bool:
        try:
            return any(element.GetCurrentPropertyValue(d) for d in (CAN_TOGGLE, CAN_SELECT, CAN_INVOKE, CAN_EXPAND, CAN_SET))
        except (COMError, OSError):
            return False

    def press_named(self, window, names) -> str:
        """All names are looked up before anything is pressed, so a wrong one presses nothing."""
        return self.press([self._find(window, name) for name in names])

    def fill_named(self, window, box, text) -> str:
        return self.fill(self._find(window, box), text)

    def _press(self, element, handle) -> bool:
        _automation, client = inspector._automation()
        try:
            control = {detail: element.GetCurrentPropertyValue(detail) for detail in DETAILS}
        except (COMError, OSError):
            raise Refused("That control is gone. Look at the window again.") from None
        way = next(iter(ways(control)), None)
        if not way:
            raise Refused("That control cannot be pressed in the background.")
        kind = inspector.CONTROL_KINDS.get(control[KIND])
        # Invoking an item in a list opens it, which is what a double-click does.
        opens = way == "invoke" and kind in PICKED
        self._authorise(Action("double_click" if opens else "click"), element, handle)
        self.driver.control.check()
        try:
            if way == "toggle":
                element.GetCurrentPattern(10015).QueryInterface(client.IUIAutomationTogglePattern).Toggle()
            elif way == "select":
                element.GetCurrentPattern(10010).QueryInterface(client.IUIAutomationSelectionItemPattern).Select()
            elif way == "invoke":
                element.GetCurrentPattern(10000).QueryInterface(client.IUIAutomationInvokePattern).Invoke()
            else:
                pattern = element.GetCurrentPattern(10005).QueryInterface(client.IUIAutomationExpandCollapsePattern)
                pattern.Collapse() if pattern.CurrentExpandCollapseState == 1 else pattern.Expand()
        except (COMError, OSError, ValueError) as error:
            if getattr(error, "hresult", 0) == TIMED_OUT:
                return True
            raise Refused("The app did not accept that press.") from error
        return False

    def fill(self, control, text) -> str:
        """Replace what is in a box."""
        if len(text) > MAX_TEXT * 10 or any(ord(c) < 32 and c not in "\r\n\t" for c in text):
            raise Refused("That text is too long or contains control characters.")
        element, handle = self._control(control)
        _automation, client = inspector._automation()
        cannot = "That box cannot be filled in the background."
        try:
            if not element.GetCurrentPropertyValue(CAN_SET) or element.GetCurrentPropertyValue(READ_ONLY):
                raise Refused(cannot)
            # A password box can fail to say it is one until asked directly, so ask before reading it.
            old = "" if element.CurrentIsPassword else element.GetCurrentPropertyValue(VALUE) or ""
            document = element.CurrentControlType == 50030 or "\n" in old.strip() or "\r" in old.strip()
        except (COMError, OSError):
            raise Refused("That control is gone. Look at the window again.") from None
        before, front = {w.window for w in inspector.open_windows()}, inspector.foreground()
        self._authorise(Action("type", text), element, handle)
        if document and old.strip() and not self.approve(
                f"Replace all the text in this document?\nIt now starts: {' '.join(old.split())[:100]}"):
            raise Refused("The user did not allow it.")
        self.driver.control.check()
        try:
            element.GetCurrentPattern(10002).QueryInterface(client.IUIAutomationValuePattern).SetValue(text)
        except (COMError, OSError, ValueError) as error:
            raise Refused(cannot) from error
        return self._after(handle, before, front)

    # Things the user will see

    def show_window(self, window) -> str:
        target = self._window(window)
        if target.window in self.moved:
            self._put_back(target.window)
        return "It is in front." if windows.show(target.window) else "It is open, but not in front."

    def open_link(self, url) -> str:
        if len(url) > MAX_LINK or not re.fullmatch(r"https?://[^\s\\\"<>@]+", url):
            raise Refused(f"Only plain web addresses of up to {MAX_LINK} characters can be opened.")
        if not self.approve(f"Open this in your browser?\n{url}"):
            raise Refused("The user did not allow it.")
        self.driver.control.check()
        os.startfile(url)
        return "Opened in the user's browser, where they can see it."

    def use_mouse(self, reason) -> str:
        if not self.driver.control.shares_mouse and not self.allow_mouse(" ".join(reason.split())[:200]):
            raise Refused("The user wants to keep the mouse. Work in the background or finish.")
        self.settle()
        return "You may now use the computer tools until this command ends. Bring the app up with show_window first."


def photograph(handle) -> Image.Image:
    """A picture of one window, even when it is covered or off the screen."""
    window, box = wintypes.HWND(handle), wintypes.RECT()
    user32.GetWindowRect(window, ctypes.byref(box))
    width, height = box.right - box.left, box.bottom - box.top
    if not (0 < width <= 10000 and 0 < height <= 10000):
        raise Refused("That window has no picture.")
    screen = ctypes.c_void_p(user32.GetWindowDC(window))
    memory = ctypes.c_void_p(gdi32.CreateCompatibleDC(screen))
    bitmap = ctypes.c_void_p(gdi32.CreateCompatibleBitmap(screen, width, height))
    old = ctypes.c_void_p(gdi32.SelectObject(memory, bitmap))
    try:
        user32.PrintWindow(window, memory, 2)  # 2 includes parts drawn by the graphics card
        header = wintypes.DWORD * 10
        info = header(40, width, -height & 0xFFFFFFFF, 1 | 32 << 16)  # top row first, 32 bits a pixel
        pixels = ctypes.create_string_buffer(width * height * 4)
        gdi32.SelectObject(memory, old)
        if not gdi32.GetDIBits(memory, bitmap, 0, height, pixels, ctypes.byref(info), 0):
            raise Refused("That window has no picture.")
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(window, screen)
    image = Image.frombuffer("RGB", (width, height), pixels, "raw", "BGRX", 0, 1)
    image.thumbnail((PICTURE_SIZE, PICTURE_SIZE), Image.Resampling.LANCZOS)
    return image


NUMBER, TEXT = {"type": "integer"}, {"type": "string"}
BACKGROUND_TOOLS = [
    _tool("look_at_window", "List the controls and text in a window, each with its number.", window=NUMBER),
    _tool("picture_of_window", "Take a picture of one window. Use it only when the list of controls is not enough, "
          "such as for a chart or a photo.", window=NUMBER),
    _tool("press", "Press one or more controls of a window in order, by number: buttons, tabs, menus, check boxes "
          "and list items. The answer says what changed. Send a whole sequence in one call when you can.",
          controls={"type": "array", "items": NUMBER}),
    _tool("fill", "Replace the text in a box. The answer says what changed.", control=NUMBER, text=TEXT),
    _tool("show_window", "Bring a window to the front. Only when the user asked to see or open something.",
          window=NUMBER),
    _tool("open_link", "Open a web address in the user's browser. The user sees the address and is asked first.",
          url=TEXT),
    _tool("use_mouse", "Ask the user to let you use the real mouse, keyboard and screen for the rest of this command. "
          "Only when a step cannot be done any other way. Say which step in a few plain words.", reason=TEXT),
]
# Small models mix up a control's number with what it says, such as [32] and "Two", so they use names.
BY_NAME = {
    "press": _tool("press", "Press one or more controls of a window in order: buttons, tabs, menus, check boxes and list "
                   'items. Copy each name exactly as listed, such as "Save". The answer says what changed. Send a whole '
                   "sequence in one call.", window=NUMBER, names={"type": "array", "items": TEXT}),
    "fill": _tool("fill", "Replace the text in a box. Copy its name exactly as listed. The answer says what changed.",
                  window=NUMBER, box=TEXT, text=TEXT),
}

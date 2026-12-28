"""Carries out mouse and keyboard actions, after checking each one."""

import os
from contextlib import contextmanager

from PIL import Image, ImageGrab

from . import inspector, windows
from .geometry import fit_size
from .policy import Action, Decision, Verdict, can_be_allowed, decide, is_window_of

MAX_WAIT_SECONDS = 10
MAX_SCROLL = 20
MAX_REPEAT = 20
MAX_TEXT = 2000
MODIFIERS = {"ctrl", "alt", "shift", "win"}
KEY_NAMES = {"return": "enter", "escape": "esc", "super": "win", "control": "ctrl",
             "page_up": "pageup", "page_down": "pagedown", "del": "delete"}


class Refused(Exception):
    """The action was not carried out. The text says why."""


def parse_keys(combo: str) -> list[str]:
    keys = [KEY_NAMES.get(k, k) for k in combo.strip().lower().split("+")]
    *modifiers, last = keys
    if "win" in keys:
        raise Refused("The Windows key can leave the allowed apps.")
    if last not in windows.KEYS or last in MODIFIERS or any(m not in MODIFIERS for m in modifiers):
        raise Refused(f"Unknown key: {combo}")
    order = ("ctrl", "alt", "shift")
    return sorted(set(modifiers), key=order.index) + [last]


class Driver:
    """Points are in pixels of the screenshots that `screenshot` returns."""

    def __init__(self, control, watch, allowed, approve=None, on_target=None, on_action=None,
                 approve_app=None, make_room=None, blocked=(), careful=False, look_only=False,
                 in_background=False):
        self.control, self.watch = control, watch
        self.allowed = allowed  # shared, so an approval lasts for the whole conversation
        self.declined = set()
        self.blocked = tuple(blocked)  # app names the user never wants touched
        self.careful = careful  # ask before every click, key and piece of text
        self.look_only = look_only
        self.in_background = in_background  # never bring a window forward on our own
        self.approve_app = approve_app  # app name -> bool; None means no other app may be used
        self.make_room = make_room or (lambda *_points: None)  # moves our window off these points
        self.approve = approve or (lambda _action, _target, _reason: False)
        self.on_target = on_target or (lambda _x, _y: None)
        self.on_action = on_action or (lambda _action, _target: None)
        self.screen = windows.screen_size()
        width, height = fit_size(*self.screen)
        scale = min(1, 1920 / width, 1080 / height)
        self.size = round(width * scale), round(height * scale)
        self._sent = watch.seen

    # Looking

    def screenshot(self) -> Image.Image:
        self.control.check()
        image = ImageGrab.grab().convert("RGB")
        return image if image.size == self.size else image.resize(self.size, Image.Resampling.LANCZOS)

    def zoom(self, region) -> Image.Image:
        """Part of the screen at full detail, no larger than a screenshot."""
        self.control.check()
        x0, y0, x1, y1 = region
        if x1 <= x0 or y1 <= y0:
            raise Refused("The area to zoom into is empty.")
        left, top = self.to_screen((x0, y0))
        right, bottom = self.to_screen((min(x1, self.size[0] - 1), min(y1, self.size[1] - 1)))
        image = ImageGrab.grab((left, top, right + 1, bottom + 1)).convert("RGB")
        scale = min(self.size[0] / image.width, self.size[1] / image.height, 4)
        return image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))),
                            Image.Resampling.LANCZOS)

    def cursor(self):
        x, y = windows.cursor()
        return (min(max(x * self.size[0] // self.screen[0], 0), self.size[0] - 1),
                min(max(y * self.size[1] // self.screen[1], 0), self.size[1] - 1))

    def to_screen(self, point):
        x, y = point
        if not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            raise Refused(f"({x}, {y}) is outside the screen.")
        return (min(round((x + 0.5) * self.screen[0] / self.size[0] - 0.5), self.screen[0] - 1),
                min(round((y + 0.5) * self.screen[1] / self.size[1] - 0.5), self.screen[1] - 1))

    # Checking

    def _allow(self, action, look):
        """Return the target once the action may run, asking the user if needed."""
        approved = None
        for _ in range(5):
            self.control.check()
            target = look()
            if approved == target:
                return target
            if self.look_only:
                raise Refused("The user only wants you to look.")
            if self.is_blocked(target):
                raise Refused("The user has blocked that app.")
            verdict = decide(action, target, self.allowed, os.getpid())
            if self.careful and verdict.decision is Decision.RUN and action.kind not in ("move", "scroll"):
                verdict = Verdict(Decision.ASK, "You chose to approve every action.")
            if verdict.decision is Decision.REFUSE:
                raise Refused(verdict.reason)
            if verdict.decision is Decision.ASK_APP:
                self.use_app(target)
                self._bring_back(target.window)
                continue
            if verdict.decision is Decision.RUN:
                return target
            with self.control.user_turn():
                yes = self.approve(action, target, verdict.reason)
            self.control.check()
            if not yes:
                raise Refused("The user did not allow it.")
            self._bring_back(target.window)
            approved = target
        raise Refused("The screen kept changing.")

    def _bring_back(self, window):
        if not self.in_background or self.control.shares_mouse:
            windows.bring_back(window)

    def is_blocked(self, target):
        return any(is_window_of(target, name) for name in self.blocked)

    def read_window(self) -> str:
        """The text in the front window, as the app describes it to Windows."""
        self.control.check()
        target = inspector.at_focus()
        if self.look_only or target.pid == os.getpid():
            raise Refused("Click the window you want to read first.")
        self.use_app(target)
        self.control.check()
        text = inspector.window_text(target.window)
        return f"{target.title}\n{text}" if text else "That app does not share its text. Use a screenshot."

    def use_app(self, target):
        """Make sure the user has allowed this window's program."""
        if target.app in self.allowed or target.pid in self.allowed:
            return
        if self.is_blocked(target):
            raise Refused("The user has blocked that app.")
        if not can_be_allowed(target):
            raise Refused("That app is off limits.")
        self.ask_for_app(target.app)
        self.allowed.add(target.app)

    def ask_for_app(self, name):
        self.control.check()
        if self.approve_app is None:
            raise Refused(f"{name} is not allowed for this task.")
        if name not in self.declined:
            with self.control.user_turn():
                yes = self.approve_app(name)
            self.control.check()
            if yes:
                return
            self.declined.add(name)
        raise Refused(f"The user did not allow {name}. Do not use it.")

    # Sending

    def _send(self, *events):
        self.control.check()
        self._send_now(*events)

    def _send_now(self, *events):
        if not windows.send(*events):
            self.control.stop("Windows blocked the input.")
        self._sent += len(events)
        if not self.watch.confirm_seen(self._sent):
            self.control.stop("The takeover check stopped working.")

    @contextmanager
    def _hold(self, press, release):
        self.control.check()
        try:
            self._send_now(press)
            yield
        finally:
            self._send_now(release)  # always, even after Stop or a pause

    def _glide(self, x, y):
        width, height = self.screen
        self._send(windows.mouse_input(windows.MOVE | windows.ABSOLUTE,
                                       -(-x * 65536 // width), -(-y * 65536 // height)))

    def _button(self, button):
        if windows.buttons_swapped():
            button = {"left": "right", "right": "left"}.get(button, button)
        down, up = windows.BUTTONS[button]
        return windows.mouse_input(down), windows.mouse_input(up)

    @contextmanager
    def _modifiers(self, names):
        if not names:
            yield
            return
        with self._hold(windows.key_input(names[0]), windows.key_input(names[0], up=True)):
            with self._modifiers(names[1:]):
                yield

    # Acting

    def _aim(self, kind, point, also=()):
        """Move over an allowed target and confirm it is still the same one."""
        x, y = self.to_screen(point)

        def look():
            return inspector.at_point(x, y)

        self.make_room((x, y), *also)
        self._allow(Action("move"), look)
        self.on_target(x, y)
        self._glide(x, y)
        self.control.sleep(0.12)  # lets hover effects settle
        target = self._allow(Action(kind), look)
        if look() != target:
            raise Refused("The control changed just before the click.")
        self.on_action(Action(kind), target)
        return target

    def move(self, point):
        self._aim("move", point)

    def click(self, point, button="left", count=1, modifiers=()):
        if button not in windows.BUTTONS or count not in (1, 2, 3):
            raise Refused("Unknown kind of click.")
        names = [KEY_NAMES.get(m, m) for m in modifiers]
        if any(n not in ("ctrl", "alt", "shift") for n in names):
            raise Refused("Only Ctrl, Alt and Shift can be held during a click.")
        kind = "right_click" if button == "right" else "double_click" if count > 1 else "click"
        self._aim(kind, point)
        press, release = self._button(button)
        with self._modifiers(names):
            for _ in range(count):
                with self._hold(press, release):
                    pass

    def drag(self, start, end):
        x, y = self.to_screen(end)
        self.make_room((x, y), self.to_screen(start))
        self._allow(Action("drag"), lambda: inspector.at_point(x, y))
        self._aim("drag", start, also=[(x, y)])
        sx, sy = self.to_screen(start)
        press, release = self._button("left")
        with self._hold(press, release):
            for step in range(1, 13):
                self.control.sleep(0.015)
                self._glide(sx + (x - sx) * step // 12, sy + (y - sy) * step // 12)
            self.control.sleep(0.05)
            target = inspector.at_point(x, y)
            if target.pid not in self.allowed and target.app not in self.allowed:
                raise Refused("Another app appeared where the drag would end.")

    def scroll(self, point, direction, amount):
        if direction not in ("up", "down", "left", "right") or not 1 <= amount <= MAX_SCROLL:
            raise Refused(f"Scroll 1 to {MAX_SCROLL} steps up, down, left or right.")
        self._aim("scroll", point)
        flag = windows.WHEEL if direction in ("up", "down") else windows.SIDE_WHEEL
        data = 120 if direction in ("up", "right") else -120
        for _ in range(amount):
            self._send(windows.mouse_input(flag, data=data))
            self.control.sleep(0.02)

    def type(self, text):
        text = text.replace("\r\n", "\n")
        if len(text) > MAX_TEXT:
            raise Refused(f"Type at most {MAX_TEXT} characters at a time.")
        if any(ord(c) < 32 and c not in "\n\t" for c in text):
            raise Refused("The text contains control characters.")
        chunk = ""
        for char in text:
            if char in "\n\t":
                self._type_chunk(chunk)
                chunk = ""
                self.key("enter" if char == "\n" else "tab")
            else:
                chunk += char
        self._type_chunk(chunk)

    def _type_chunk(self, text):
        if not text:
            return
        target = self._allow(Action("type", text), inspector.at_focus)
        self.on_action(Action("type", text), target)
        for char in text:
            if inspector.foreground() != target.window:
                raise Refused("Another window took the keyboard.")
            raw = char.encode("utf-16-le")
            units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
            self._send(*(windows.text_input(u, up) for up in (False, True) for u in units))
            self.control.sleep(0.008)

    def key(self, combo, repeat=1):
        *modifiers, last = parse_keys(combo)
        if not 1 <= repeat <= MAX_REPEAT:
            raise Refused(f"Repeat a key at most {MAX_REPEAT} times.")
        for _ in range(repeat):
            target = self._allow(Action("key", "+".join([*modifiers, last])), inspector.at_focus)
            self.on_action(Action("key", combo), target)
            with self._modifiers(modifiers):
                if inspector.foreground() != target.window:
                    raise Refused("Another window took the keyboard.")
                with self._hold(windows.key_input(last), windows.key_input(last, up=True)):
                    pass
            self.control.sleep(0.02)

    def wait(self, seconds):
        if not 0 <= seconds <= MAX_WAIT_SECONDS:
            raise Refused(f"Wait at most {MAX_WAIT_SECONDS} seconds.")
        self.control.sleep(seconds)

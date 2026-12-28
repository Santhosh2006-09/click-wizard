"""Finds and opens apps by the names people use for them."""

import difflib
import os
import re
import time

from . import inspector, windows
from .driver import Refused
from .policy import can_be_allowed, is_window_of, plain

OFF_LIMITS = re.compile(
    r"terminal|command prompt|powershell|\bcmd\b|bash|\bwsl\b|registry|task manager|^run$|uninstall|"
    r"windows tools|windows security|system configuration|computer management|credential", re.IGNORECASE)
OPEN_SECONDS = 15
FRAME = "applicationframehost.exe"


def installed() -> dict[str, str]:
    """Names in the Start menu, with the ID that Windows opens each one by."""
    inspector._automation()  # sets up COM on this thread
    import comtypes.client

    folder = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder")
    items = folder.Items()
    return {item.Name: item.Path for item in (items.Item(i) for i in range(items.Count))}


def pick(name, names) -> str | None:
    exact = [n for n in names if plain(n) == plain(name)]
    partial = [n for n in names if plain(name) in plain(n)]
    return exact[0] if exact else partial[0] if len(partial) == 1 else None


class AppOpener:
    def __init__(self, driver, present=None, restore=windows.restore):
        self.driver = driver
        self.restore = restore  # un-minimises a window
        self.present = present  # (window, all found, was it started, what was in front) -> text for the AI

    def open(self, name) -> str:
        """Bring an app to the front, starting it if needed. Asks the user first."""
        control = self.driver.control
        control.check()
        if OFF_LIMITS.search(name):
            raise Refused("Terminals and system tools are off limits.")
        found = [w for w in inspector.open_windows() if is_window_of(w, name)]
        if found:
            found[0] = self._wake(found[0])
            self.driver.use_app(found[0])
            return self._show(found[0], found, False)

        names = installed()
        match = pick(name, names)
        if not match:
            close = difflib.get_close_matches(name, names, 3, 0.5)
            raise Refused(f"There is no app called {name}." + (f" Similar: {', '.join(close)}." if close else ""))
        if OFF_LIMITS.search(match) or OFF_LIMITS.search(names[match]):
            raise Refused("Terminals and system tools are off limits.")
        if plain(match) in map(plain, self.driver.blocked):
            raise Refused(f"The user has blocked {match}.")
        self.driver.ask_for_app(match)

        before, front = {w.window for w in inspector.open_windows()}, inspector.foreground()
        control.check()
        os.startfile("shell:AppsFolder\\" + names[match])
        end = time.monotonic() + OPEN_SECONDS
        while time.monotonic() < end:
            control.sleep(0.05)
            new = [w for w in inspector.open_windows() if w.window not in before]
            for window in new:
                if is_window_of(window, match) and can_be_allowed(window) and not self.driver.is_blocked(window):
                    self.driver.allowed.add(window.app)
                    return self._show(window, [window], True, front)
        # A window with an unexpected name is not covered by the approval: using it asks again.
        return f"{match} was started, but its window was not recognised. Look for it again."

    def _wake(self, target):
        """Windows separates a minimised Store app from its frame, which hides whose window it is."""
        if target.app != FRAME or not windows.is_minimised(target.window):
            return target
        self.restore(target.window)
        end = time.monotonic() + 2
        while target.app == FRAME and time.monotonic() < end:
            self.driver.control.sleep(0.05)
            target = inspector.describe_window(target.window)
        return target

    def _show(self, target, found, started, front=0):
        if self.present:
            return self.present(target, found, started, front)
        if started:
            self.driver.control.sleep(0.8)  # lets the window finish drawing
        in_front = windows.show(target.window)
        self.driver.control.sleep(0.3)
        others = [f'"{w.title}"' for w in found[1:4]]
        return (f'"{target.title}" is open' + (" and in front." if in_front else ", but not in front.")
                + (f" Other windows of this app: {', '.join(others)}." if others else ""))

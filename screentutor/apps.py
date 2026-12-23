"""Finds and opens apps by the names people use for them."""

import difflib
import os
import re
import time

from . import inspector, windows
from .driver import Refused
from .policy import can_be_allowed

OFF_LIMITS = re.compile(
    r"terminal|command prompt|powershell|\bcmd\b|bash|\bwsl\b|registry|task manager|^run$|uninstall|"
    r"windows tools|windows security|system configuration|computer management|credential", re.IGNORECASE)
PROGRAMS = {"word": "winword", "powerpoint": "powerpnt", "file explorer": "explorer",
            "edge": "msedge", "paint": "mspaint", "settings": "systemsettings"}
OPEN_SECONDS = 15


def plain(name) -> str:
    name = re.sub(r"[\u200b-\u200f\ufeff]", "", name).lower().strip()
    return re.sub(r"^(microsoft|google) ", "", name)


def is_window_of(target, name) -> bool:
    """Match on the program, or on the app name that ends most window titles."""
    if target.window_class == "Progman":  # the desktop
        return False
    name = plain(name)
    program = target.app.removesuffix(".exe")
    return (program == PROGRAMS.get(name, name.replace(" ", ""))
            or plain(re.split(r"\s[-\u2013\u2014]\s", target.title)[-1]) == name)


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
    def __init__(self, driver):
        self.driver = driver

    def open(self, name) -> str:
        """Bring an app to the front, starting it if needed. Asks the user first."""
        control = self.driver.control
        control.check()
        if OFF_LIMITS.search(name):
            raise Refused("Terminals and system tools are off limits.")
        found = [w for w in inspector.open_windows() if is_window_of(w, name)]
        if found:
            self.driver.use_app(found[0])
            return self._show(found[0], found)

        names = installed()
        match = pick(name, names)
        if not match:
            close = difflib.get_close_matches(name, names, 3, 0.5)
            raise Refused(f"There is no app called {name}." + (f" Similar: {', '.join(close)}." if close else ""))
        if OFF_LIMITS.search(match) or OFF_LIMITS.search(names[match]):
            raise Refused("Terminals and system tools are off limits.")
        self.driver.ask_for_app(match)

        before = {w.window for w in inspector.open_windows()}
        control.check()
        os.startfile("shell:AppsFolder\\" + names[match])
        end = time.monotonic() + OPEN_SECONDS
        while time.monotonic() < end:
            control.sleep(0.2)
            new = [w for w in inspector.open_windows() if w.window not in before]
            for window in new:
                if is_window_of(window, match) and can_be_allowed(window):
                    self.driver.allowed.add(window.app)
                    control.sleep(0.8)  # lets the window finish drawing
                    return self._show(window, [window])
        # A window with an unexpected name is not covered by the approval: using it asks again.
        return f"{match} was started, but its window was not recognised. Take a screenshot."

    def _show(self, target, found):
        in_front = windows.show(target.window)
        self.driver.control.sleep(0.3)
        others = [f'"{w.title}"' for w in found[1:4]]
        return (f'"{target.title}" is open' + (" and in front." if in_front else ", but not in front.")
                + (f" Other windows of this app: {', '.join(others)}." if others else ""))

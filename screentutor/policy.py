"""Decides whether an action may run. Pure rules: no AI and no Windows calls."""

import re
from dataclasses import dataclass
from enum import Enum


class Decision(Enum):
    RUN = "run"
    ASK = "ask"
    ASK_APP = "ask app"  # the user has not said whether this app may be used
    REFUSE = "refuse"


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reason: str = ""


@dataclass(frozen=True)
class Action:
    kind: str  # click, double_click, right_click, drag, move, scroll, type or key
    text: str = ""  # typed text, or a key combination such as "ctrl+s"


@dataclass(frozen=True)
class Target:
    """The window and control that an action would reach."""

    pid: int = 0
    app: str = ""  # program file name in lower case, such as "excel.exe"
    window: int = 0
    title: str = ""
    window_class: str = ""
    name: str = ""
    kind: str = ""  # control type, such as "button"; empty when unknown
    password: bool = False
    elevated: bool = False


BLOCKED_APPS = {
    "cmd.exe", "powershell.exe", "powershell_ise.exe", "pwsh.exe", "windowsterminal.exe",
    "openconsole.exe", "conhost.exe", "wt.exe", "mintty.exe", "bash.exe", "wsl.exe",
    "regedit.exe", "mmc.exe", "taskmgr.exe", "consent.exe", "credentialuibroker.exe",
    "sechealthui.exe", "msconfig.exe", "useraccountcontrolsettings.exe",
}
BLOCKED_CLASSES = {"consolewindowclass", "cascadia_hosting_window_class", "mintty"}
# Parts of Windows that lead to every other app. The AI opens apps by name instead.
SHELL_APPS = {"searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
              "lockapp.exe", "applicationframehost.exe"}
SHELL_CLASSES = {"shell_traywnd", "shell_secondarytraywnd", "notifyiconoverflowwindow",
                 "toplevelwindowforoverflowxamlisland", "xamlexplorerhostislandwindow"}
BROWSERS_AND_CHAT = {
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "arc.exe",
    "whatsapp.exe", "whatsapp.root.exe", "telegram.exe", "discord.exe", "slack.exe",
    "teams.exe", "ms-teams.exe", "signal.exe", "outlook.exe", "olk.exe", "thunderbird.exe",
}
TEXT_AREAS = {"document", "edit", "data item", "header item"}


def _words(*phrases):
    return re.compile(r"\b(?:" + "|".join(phrases) + r")\b", re.IGNORECASE)


BLOCKED_NAMES = _words(
    r"pay(?: now)?", "payment", "buy", "purchase", "place (?:your )?order", "checkout",
    "check out", "password", "passcode", "card number", "cvv", "cvc", "firewall",
    r"virus & threat protection", r"privacy & security", "windows security", "terminal",
)
RISKY_NAMES = _words(
    "delete", "remove", "erase", "clear", "empty", "send", "submit", "post", "publish",
    "share", "reply", "install", "uninstall", "accept", "agree", "allow", "authorize",
    "save", "don.t save", "overwrite", "replace", "discard", "close", "exit", "sign out",
    "log out", "restart", "shut down", "reset", "format", "yes", "ok", "confirm",
)
RISKY_KEYS = {
    "alt+f4": "close the window", "ctrl+w": "close the document", "ctrl+f4": "close the document",
    "ctrl+s": "save over the file", "ctrl+p": "print",
    "ctrl+shift+s": "save a file", "ctrl+shift+w": "close the window",
    "shift+delete": "delete permanently",
}


def _refuse(reason):
    return Verdict(Decision.REFUSE, reason)


def _ask(reason):
    return Verdict(Decision.ASK, reason)


PROGRAMS = {"word": "winword", "powerpoint": "powerpnt", "file explorer": "explorer",
            "edge": "msedge", "paint": "mspaint", "settings": "systemsettings"}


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


def _never(target) -> str:
    """Why this window can never be used, or an empty string."""
    if target.elevated:
        return "That app is running as administrator."
    if target.app in BLOCKED_APPS or target.window_class.lower() in BLOCKED_CLASSES:
        return "Terminals and system tools are off limits."
    if target.window_class == "#32770" and target.app == "explorer.exe" and target.title == "Run":
        return "The Run box is off limits."
    if target.app in SHELL_APPS or target.window_class.lower() in SHELL_CLASSES:
        return "The taskbar, Start menu and notifications are off limits. Use open_app to switch apps."
    return ""


def can_be_allowed(target) -> bool:
    return bool(target.app) and not _never(target)


def decide(action: Action, target: Target, allowed: set, own_pid: int) -> Verdict:
    """`allowed` holds program names, or process numbers for one exact window's program."""
    keys = action.text.lower().split("+") if action.kind == "key" else []
    combo = "+".join(keys)

    if not target.pid or not target.window:
        return _refuse("Windows is not showing which app is there.")
    if target.pid == own_pid:
        return _refuse("Click Wizard cannot control its own window.")
    if reason := _never(target):
        return _refuse(reason)
    if target.pid not in allowed and target.app not in allowed:
        return Verdict(Decision.ASK_APP, f"{target.app or 'That app'} is not allowed for this task.")
    if target.password:
        return _refuse("Type passwords yourself.")
    leaves_app = "win" in keys or (
        keys and ("alt" in keys and keys[-1] in ("tab", "esc", "delete")
                  or "ctrl" in keys and keys[-1] == "esc"))
    if leaves_app:
        return _refuse("That shortcut can leave the allowed apps.")

    in_text = target.kind in TEXT_AREAS
    if action.kind in ("move", "scroll"):
        return Verdict(Decision.RUN)
    if BLOCKED_NAMES.search(target.name) and (action.kind == "type" or not in_text):
        return _refuse("Payments, passwords and security settings are off limits.")

    if action.kind == "type":
        return Verdict(Decision.RUN) if target.kind else _ask("The text box could not be identified.")

    if action.kind == "key":
        if combo in RISKY_KEYS:
            return _ask(f"This may {RISKY_KEYS[combo]}.")
        if keys[-1] == "enter" and "ctrl" in keys:
            return _ask("This may send or submit something.")
        if keys[-1] == "delete" and target.app == "explorer.exe":
            return _ask("This may remove files.")
        if keys[-1] == "enter" and target.app in BROWSERS_AND_CHAT:
            return _ask("This may send or submit something.")
        if keys[-1] == "enter" and target.app == "explorer.exe":
            return _ask("This may open or run a file.")
        presses_control = keys[-1] in ("enter", "space") and not in_text
        if not presses_control:
            return Verdict(Decision.RUN)

    if in_text and action.kind != "double_click":
        return Verdict(Decision.RUN)
    if not target.kind or not target.name.strip():
        return _ask("Windows does not say what this control does.")
    if RISKY_NAMES.search(target.name):
        return _ask("This may change, send or remove something.")
    if action.kind == "double_click" and target.app == "explorer.exe":
        return _ask("This may open or run a file.")
    return Verdict(Decision.RUN)

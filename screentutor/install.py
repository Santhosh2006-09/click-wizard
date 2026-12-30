"""Puts the packaged app in place for this user, and takes it out again. No administrator rights needed."""

import os
import shutil
import subprocess
import sys
import time
import winreg
from pathlib import Path

from . import NAME, local, windows
from .store import Settings, home
from .tray import WINDOW_CLASS, WM_LEAVE, tell_running

PROGRAM = "ClickWizard.exe"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
LISTED = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ClickWizard"


def place() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "ClickWizard"


def _shell():
    import comtypes.client

    return comtypes.client.CreateObject("WScript.Shell", dynamic=True)


def shortcuts(shell) -> list[Path]:
    return [Path(shell.SpecialFolders(name)) / f"{NAME}.lnk" for name in ("Desktop", "Programs")]


def _close_running(seconds=15):
    tell_running(WM_LEAVE)
    end = time.monotonic() + seconds
    while windows.user32.FindWindowW(WINDOW_CLASS, None):
        if time.monotonic() > end:
            raise OSError(f"{NAME} is still running. Quit it from its icon near the clock, then try again.")
        time.sleep(0.2)
    time.sleep(1)  # its files are let go a moment later


def _remove(folder: Path):
    """Delete an earlier copy, but never a folder that is something else."""
    if folder.exists():
        if not (folder / PROGRAM).is_file():
            raise OSError(f"{folder} is not a copy of {NAME}, so it was left alone.")
        shutil.rmtree(folder)


def copy_program(source: Path, target: Path):
    """The old copy stays until the new one is complete."""
    if source.resolve() == target.resolve():
        return
    fresh, old = target.with_name(target.name + ".new"), target.with_name(target.name + ".old")
    _remove(fresh)
    _remove(old)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, fresh)
    if target.exists():
        if not (target / PROGRAM).is_file():
            raise OSError(f"{target} is not a copy of {NAME}, so it was left alone.")
        target.rename(old)
    fresh.rename(target)
    _remove(old)


def install(listen=False):
    if not getattr(sys, "frozen", False):
        sys.exit("Build the app first: see Build it as an app in README.md.")
    _close_running()
    copy_program(Path(sys.executable).parent, place())
    program = place() / PROGRAM
    shell = _shell()
    for path in shortcuts(shell):
        link = shell.CreateShortcut(str(path))
        link.TargetPath, link.WorkingDirectory = str(program), str(place())
        link.Description = "Say what you want done on this PC"
        link.Save()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        winreg.SetValueEx(key, "ClickWizard", 0, winreg.REG_SZ, f'"{program}" --background')
    size = sum(f.stat().st_size for f in place().rglob("*") if f.is_file()) // 1024
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, LISTED) as key:
        for name, value in {"DisplayName": NAME, "DisplayIcon": str(program), "DisplayVersion": "0.2.0",
                            "InstallLocation": str(place()), "UninstallString": f'"{program}" --uninstall'}.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name, value in {"EstimatedSize": size, "NoModify": 1, "NoRepair": 1}.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
    new_user = not (home() / "settings.json").exists()
    if listen or new_user:
        settings = Settings.load()
        settings.listen = settings.listen or listen
        if new_user and local.downloaded():
            settings.model = local.MODEL  # already there and costs nothing
        settings.save()
    subprocess.Popen([str(program)], cwd=place())


def uninstall():
    windows.user32.MessageBoxW.argtypes = [windows.wintypes.HWND, *[windows.wintypes.LPCWSTR] * 2, windows.wintypes.UINT]
    if windows.user32.MessageBoxW(None, f"Remove {NAME} from this PC?\n\nYour settings and activity log stay in {home()}.",
                                  NAME, 0x4 | 0x20) != 6:
        return
    try:
        _close_running()
    except OSError as error:
        windows.user32.MessageBoxW(None, str(error), NAME, 0x10)
        return
    for path in shortcuts(_shell()):
        path.unlink(missing_ok=True)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "ClickWizard")
    except FileNotFoundError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, LISTED)
    except FileNotFoundError:
        pass
    if (place() / PROGRAM).is_file():  # a running program cannot delete itself
        subprocess.Popen(f'cmd.exe /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{place()}"', cwd=os.environ["TEMP"],
                         creationflags=subprocess.CREATE_NO_WINDOW)

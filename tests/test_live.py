"""Uses the real mouse and keyboard. Keep your hands off while it runs: pytest -m live"""

import ctypes
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytestmark = [pytest.mark.live, pytest.mark.skipif(sys.platform != "win32", reason="Windows only")]

from screentutor import inspector, windows  # noqa: E402
from screentutor.autopilot import NOTE, Sheet, run_task  # noqa: E402
from screentutor.control import Paused, RunControl, Stopped  # noqa: E402
from screentutor.driver import Driver, Refused  # noqa: E402
from screentutor.policy import Target  # noqa: E402
from screentutor.watch import Watch, WatchError  # noqa: E402

windows.use_real_pixels()


class Window:
    def __init__(self, title, x):
        script = Path(__file__).with_name("live_window.py")
        self.process = subprocess.Popen([sys.executable, str(script), title, str(x)],
                                        stdout=subprocess.PIPE, text=True)
        _, self.pid, self.at = json.loads(self.process.stdout.readline())
        self.events = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.events.append(json.loads(line))

    def got(self, name):
        return [e for e in self.events if e[0] == name]


@pytest.fixture(scope="module")
def pair():
    both = Window("Allowed", 80), Window("Not allowed", 560)
    yield both
    for window in both:
        window.process.terminate()


@pytest.fixture
def desk(pair):
    pair[0].events.clear()
    pair[1].events.clear()
    control = RunControl()
    with Watch(control) as watch:
        driver = Driver(control, watch, {pair[0].pid})
        # tkinter's drawing pad does not say what kind of control it is, so it asks.
        driver.approve = lambda _action, target, _reason: target.name == "Drawing pad"
        yield control, driver, *pair


def shot(driver, point):
    return point[0] * driver.size[0] / driver.screen[0], point[1] * driver.size[1] / driver.screen[1]


def as_user(*events):
    """Input without our tag, which is how the user's own input looks to the app."""
    windows.send(*events)


def press_stop_shortcut():
    for up in (False, True):
        for name in ("ctrl", "alt", "q"):
            as_user(windows.key_input(name, up, tag=0))


def test_clicks_land_within_3_pixels(desk):
    _, driver, window, _ = desk
    x, y = window.at["pad"]
    spots = [(x + dx, y + dy) for dx in (-180, -61, 0, 97, 180) for dy in (-80, 0, 73)]
    for spot in spots:
        driver.click(shot(driver, spot))
    time.sleep(0.2)
    landed = [e[1:] for e in window.got("down")]
    assert len(landed) == len(spots)
    assert max(max(abs(a - c), abs(b - d)) for (a, b), (c, d) in zip(spots, landed)) <= 3


def test_every_kind_of_input(desk):
    control, driver, window, _ = desk
    pad = shot(driver, window.at["pad"])
    driver.click(pad, button="right")
    driver.click(pad, count=2)
    driver.scroll(pad, "down", 3)
    driver.drag((pad[0] - 100, pad[1]), (pad[0] + 100, pad[1] + 40))
    driver.click(shot(driver, window.at["entry"]))
    driver.type("Café 5€ 😀")
    time.sleep(0.2)
    assert len(window.got("right")) == 1 and len(window.got("double")) == 1
    assert sum(e[1] for e in window.got("wheel")) == -360
    down, up = window.got("down")[-1], window.got("up")[-1]
    assert up[1] - down[1] == pytest.approx(200 * driver.screen[0] / driver.size[0], abs=4)
    assert window.got("text")[-1][1] == "Café 5€ 😀"
    driver.key("ctrl+a")
    driver.key("backspace")
    time.sleep(0.2)
    assert window.got("text")[-1][1] == ""
    assert not control.paused  # our own input never counts as the user


@pytest.mark.parametrize("attempt", range(20))
def test_shortcut_stops_within_half_a_second(desk, attempt):
    control, driver, window, _ = desk
    began = []

    def interrupt():
        time.sleep(0.25 + attempt * 0.01)
        began.append(time.monotonic())
        press_stop_shortcut()

    x, y = shot(driver, window.at["pad"])
    helper = threading.Thread(target=interrupt)
    helper.start()
    with pytest.raises((Stopped, Paused)):
        while True:
            driver.drag((x - 100, y), (x + 100, y))
    ended = time.monotonic()
    helper.join()  # the shortcut is fully pressed before anything is checked
    while not control.stopped and time.monotonic() - began[0] < 1:
        time.sleep(0.005)
    assert control.stopped and time.monotonic() - began[0] < 0.5 and ended - began[0] < 0.5
    time.sleep(0.05)
    assert not any(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000 for k in (1, 2, 0x10, 0x11, 0x12))
    before = len(window.events)
    with pytest.raises(Stopped):
        driver.click((x, y))
    time.sleep(0.05)
    assert len(window.events) == before


@pytest.mark.parametrize("event", ["mouse", "key"])
def test_user_input_always_pauses(desk, event):
    control, driver, window, _ = desk
    for _ in range(10):
        driver.move(shot(driver, window.at["pad"]))
        assert not control.paused
        as_user(windows.mouse_input(windows.MOVE, 3, 0, tag=0) if event == "mouse"
                else windows.key_input("shift", tag=0), *([] if event == "mouse" else [windows.key_input("shift", True, tag=0)]))
        time.sleep(0.02)
        with pytest.raises(Paused):
            driver.click(shot(driver, window.at["pad"]))
        control.resume()
        control.wait_for_continue()
    assert window.got("down") == []


def test_other_apps_and_own_window_are_refused(desk):
    _, driver, window, other = desk
    driver.approve = lambda *_: True  # approval must not matter
    where = shot(driver, other.at["pad"])
    before = windows.cursor()
    for act in (lambda: driver.click(where), lambda: driver.move(where), lambda: driver.scroll(where, "up", 1),
                lambda: driver.drag(shot(driver, window.at["pad"]), where)):
        with pytest.raises(Refused):
            act()
    windows.bring_back(inspector.at_point(*other.at["pad"]).window)
    time.sleep(0.2)
    if inspector.foreground() == inspector.at_point(*other.at["pad"]).window:
        with pytest.raises(Refused):
            driver.type("secret")
    time.sleep(0.1)
    assert other.events == [] and windows.cursor() == before


def test_risky_button_waits_for_a_yes(desk):
    _, driver, window, _ = desk
    where = shot(driver, window.at["delete"])
    with pytest.raises(Refused):
        driver.click(where)
    assert window.got("deleted") == []
    driver.approve = lambda *_: True
    driver.click(where)
    time.sleep(0.1)
    assert len(window.got("deleted")) == 1


def test_password_box_is_refused(desk):
    _, driver, window, _ = desk
    driver.approve = lambda *_: True
    assert inspector.at_point(*window.at["password"]).password
    with pytest.raises(Refused, match="passwords"):
        driver.click(shot(driver, window.at["password"]))


def find_window(test, seconds=5):
    found, user32 = [], ctypes.windll.user32
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def visit(handle, _):
        name, kind = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(ctypes.c_void_p(handle), name, 256)
        user32.GetClassNameW(ctypes.c_void_p(handle), kind, 256)
        if user32.IsWindowVisible(ctypes.c_void_p(handle)) and test(name.value, kind.value):
            pid = inspector.wintypes.DWORD()
            user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(pid))
            found.append(Target(pid=pid.value, window=handle))
        return True

    end = time.monotonic() + seconds
    while not found and time.monotonic() < end:
        ctypes.windll.user32.EnumWindows(proc(visit), None)
        time.sleep(0.1)
    return found[0] if found else None


def raise_and_middle(window):
    user32 = ctypes.windll.user32
    user32.SetWindowPos(ctypes.c_void_p(window), ctypes.c_void_p(-1), 1000, 300, 0, 0, 0x0011)
    time.sleep(0.3)
    box = inspector.wintypes.RECT()
    user32.GetWindowRect(ctypes.c_void_p(window), ctypes.byref(box))
    return (box.left + box.right) // 2, (box.top + box.bottom) // 2


def test_terminal_is_refused_even_when_allowed(desk):
    _, driver, _, _ = desk
    title = f"screentutor-{time.monotonic_ns()}"
    shell = subprocess.Popen(["conhost.exe", "cmd.exe", "/k", "title", title])
    try:
        target = find_window(lambda name, _kind: title in name)
        assert target
        driver.allowed.add(target.pid)
        driver.approve = lambda *_: True
        with pytest.raises(Refused, match="Terminals"):
            driver.click(shot(driver, raise_and_middle(target.window)))
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(shell.pid)], capture_output=True)


def test_run_box_is_refused_even_when_allowed(desk):
    _, driver, _, _ = desk
    if find_window(lambda name, kind: (name, kind) == ("Run", "#32770"), 0.1):
        pytest.skip("A Run box is already open")
    subprocess.run(["explorer.exe", "shell:::{2559a1f3-21d7-11d4-bdaf-00c04f60b9f0}"])
    target = find_window(lambda name, kind: (name, kind) == ("Run", "#32770"))
    assert target
    try:
        driver.allowed.add(target.pid)
        driver.approve = lambda *_: True
        with pytest.raises(Refused, match="Run box"):
            driver.click(shot(driver, raise_and_middle(target.window)))
    finally:
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(target.window), 0x0010, 0, 0)


def test_system_processes_count_as_administrator():
    assert inspector._process(4)[1]


def test_no_task_without_the_stop_shortcut():
    with Watch(RunControl()):
        with pytest.raises(WatchError, match="Ctrl\\+Alt\\+Q"):
            with Watch(RunControl()):
                pass


@pytest.mark.parametrize("takeover", [False, True])
def test_practice_task(takeover):
    control, sheet, said = RunControl(), Sheet(), []
    try:
        with Watch(control) as watch:
            assert sheet.wait_until(lambda s: "notes" in s["boxes"], control, 10)
            driver = Driver(control, watch, {sheet.state["pid"]}, approve=lambda *_: True)
            if takeover:
                def user():
                    time.sleep(0.9)
                    as_user(windows.mouse_input(windows.MOVE, 40, 40, tag=0))
                    time.sleep(0.4)
                    control.resume()
                threading.Thread(target=user).start()
            run_task(sheet, control, driver, said.append)
        assert "pivot" in sheet.state["done"] and sheet.state["notes"] == NOTE
        assert any("Paused" in s for s in said) == takeover
    finally:
        sheet.close()

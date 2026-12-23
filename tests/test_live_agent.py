"""The whole "Do it for me" page with real input and a scripted AI: pytest -m live"""

import os
import sys
import time
import tkinter as tk

import pytest

pytestmark = [pytest.mark.live, pytest.mark.skipif(sys.platform != "win32", reason="Windows only")]

from fake_ai import act, call, finish, scripted_client  # noqa: E402
from test_live import as_user, press_stop_shortcut  # noqa: E402

from screentutor import doer, windows  # noqa: E402
from screentutor.app import App  # noqa: E402

windows.use_real_pixels()


def new_root():
    """Python can briefly fail to read its own window files when many roots are made in a row."""
    for _ in range(3):
        try:
            return tk.Tk()
        except tk.TclError:
            time.sleep(0.5)
    return tk.Tk()


class Screen:
    """Runs the real window and plays the user's part."""

    def __init__(self, turns, before=None):
        self.requests, self.said = [], []
        self.root = new_root()
        client = scripted_client([self.fill(t) for t in turns], self.requests, before=before)
        self.page = doer.add_do_it_mode(self.root, App(self.root, None), client)
        self.page.agreed = True
        self.page.mode.set("do")
        self.page.switch()
        self.page.entry.insert(0, "Make a pivot table and write a note")

    def fill(self, turn):
        """Turn control names into screenshot points when the turn is needed."""
        def ready():
            time.sleep(0.15)
            width, height = windows.screen_size()
            size = min(1920, 1080 * width // height)
            blocks = []
            for block in turn:
                spot = block["input"].get("coordinate")
                if isinstance(spot, str):
                    x1, y1, x2, y2 = self.page.sheet.state["boxes"][spot]
                    point = [(x1 + x2) // 2 * size // width, (y1 + y2) // 2 * size // width]
                    block = {**block, "input": {**block["input"], "coordinate": point}}
                blocks.append(block)
            return blocks
        return ready

    def run(self, on_change=lambda _text: None, seconds=20):
        self.page.start()
        end = time.monotonic() + seconds
        while self.page.running and time.monotonic() < end:
            self.root.update()
            text = self.page.message["text"]
            if not self.said or self.said[-1] != text:
                self.said.append(text)
                on_change(text)
            time.sleep(0.005)
        assert not self.page.running, self.said
        self.said.append(self.page.message["text"])
        self.state = self.page.sheet.state
        return self.said[-1]

    def close(self):
        self.page.close()
        self.root.destroy()


@pytest.fixture
def screen():
    made = []

    def make(*turns, **options):
        made.append(Screen(turns, **options))
        return made[-1]

    yield make
    for one in made:
        one.close()


PIVOT = [
    [act("screenshot")],
    [act("left_click", coordinate="table"), act("left_click", coordinate="insert"), act("screenshot")],
    [act("left_click", coordinate="pivot"), act("screenshot")],
]


def test_task_with_an_approval(screen):
    one = screen(*PIVOT, [act("left_click", coordinate="notes"), act("type", text="South: 435")], [finish()])

    def user(text):
        if text.startswith("Allow this?"):
            one.page.approval.winfo_children()[0].invoke()

    assert one.run(user) == "Done. All done."
    assert "pivot" in one.state["done"] and one.state["notes"] == "South: 435"
    assert any('Clicking "PivotTable"' in s for s in one.said)
    assert "5 steps" in one.page.numbers["text"]


def test_buttons_stay_on_screen(screen):
    one = screen([act("screenshot")], [act("left_click", coordinate="notes")], [finish()])
    bottoms = []

    def user(text):
        if text.startswith("Allow this?"):
            for _ in range(10):
                one.root.update()
                time.sleep(0.02)
            bottoms.append(one.page.main.winfo_rooty() + one.page.main.winfo_height())
            one.page.approval.winfo_children()[0].invoke()

    one.run(user)
    assert bottoms and bottoms[0] < windows.screen_size()[1] - 40


def test_refusing_an_approval(screen):
    one = screen([act("screenshot")], [act("left_click", coordinate="notes")], [finish("blocked", "Not allowed.")])
    one.run(lambda t: one.page.approval.winfo_children()[1].invoke() if t.startswith("Allow this?") else None)
    assert "did not allow" in str(one.requests[-1]["messages"][-1])


def test_stop_shortcut(screen):
    one = screen(*PIVOT, before=lambda n: n == 3 and press_stop_shortcut())
    assert one.run() == "Stopped. You pressed Ctrl+Alt+Q."
    assert "pivot" not in one.state["done"]


def test_takeover_then_continue(screen):
    one = screen(*PIVOT, PIVOT[2], [finish()],
                 before=lambda n: n == 3 and as_user(windows.mouse_input(windows.MOVE, 30, 30, tag=0)))
    pressed = []

    def user(text):
        if text.startswith("Paused") and not pressed:
            pressed.append(True)

            def carry_on():
                one.page.go.invoke()
                for _ in range(6):  # the hand drifts after pressing Continue
                    as_user(windows.mouse_input(windows.MOVE, 2, 0, tag=0))
                    one.root.update()
                    time.sleep(0.03)

            one.root.after(300, carry_on)

    assert one.run(user) == "Done. All done."
    assert pressed and "pivot" in one.state["done"]


def test_question(screen):
    one = screen([call("ask_user", question="Which table?")], [finish()])

    def user(text):
        if text == "Which table?":
            one.page.reply_entry.insert(0, "The sales one")
            one.page.send_reply()

    one.run(user)
    assert "The sales one" in str(one.requests[-1]["messages"][-1])


def test_nothing_starts_without_consent(screen, monkeypatch):
    one = screen([finish()])
    one.page.agreed = False
    monkeypatch.setattr(doer.messagebox, "askokcancel", lambda *_a, **_k: False)
    one.page.start()
    assert not one.page.running and one.requests == []


@pytest.mark.skipif(not os.environ.get("TEST_NOTEPAD"), reason="Set TEST_NOTEPAD=1; it opens your Notepad")
def test_notepad(tmp_path):
    """Notepad brings back your earlier tabs, so this stops if it sees any."""
    import subprocess

    from screentutor import inspector
    from screentutor.control import RunControl
    from screentutor.driver import Driver
    from screentutor.watch import Watch

    if inspector.open_windows("notepad.exe"):
        pytest.skip("Notepad is already open, and this test must not touch your notes")
    note = tmp_path / "screentutor-test.txt"
    note.write_text("")
    subprocess.Popen(["notepad.exe", str(note)])
    end = time.monotonic() + 8
    found = []
    while not found and time.monotonic() < end:
        time.sleep(0.2)
        found = [w for w in inspector.open_windows("notepad.exe") if note.stem in w.title]
    assert found
    automation, _ = inspector._automation()
    parts = automation.ElementFromHandle(found[0].window).FindAll(4, automation.CreateTrueCondition())
    tabs = sum(parts.GetElement(i).CurrentControlType == 50019 for i in range(parts.Length))
    if tabs != 1:
        pytest.skip("Notepad opened with your own tabs, so nothing was typed. Close the test tab yourself")
    control = RunControl()
    with Watch(control) as watch:
        driver = Driver(control, watch, {found[0].pid}, approve=lambda *_: True)
        windows.bring_back(found[0].window)
        time.sleep(0.8)
        assert inspector.foreground() == found[0].window
        driver.type("First line\nSecond line")
        driver.key("ctrl+a")
        driver.key("end")
        driver.type("!")
        driver.key("ctrl+s")
        time.sleep(0.8)
        assert note.read_text().splitlines() == ["First line", "Second line!"]
        driver.key("ctrl+w")

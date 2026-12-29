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
        self.page.choice.set(doer.PRACTICE)
        self.page.new_task()
        self.page.mode.set("do")
        self.page.switch()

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

    def run(self, on_change=lambda _text: None, seconds=20, command="Make a pivot table and write a note"):
        self.page.start(command)
        end = time.monotonic() + seconds
        while self.page.running and time.monotonic() < end:
            self.root.update()
            text = self.page.message["text"]
            if not self.said or self.said[-1] != text:
                self.said.append(text)
                on_change(text)
            time.sleep(0.005)
        assert not self.page.running, self.said
        self.state = self.page.sheet.state if self.page.sheet else {}
        return self.page.history.get("1.0", "end").strip().splitlines()[-1]

    def close(self):
        self.page.close()
        self.root.destroy()


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("SCREEN_TUTOR_HOME", str(tmp_path / "data"))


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
            one.page.yes.invoke()

    assert one.run(user) == "Done. All done."
    assert "pivot" in one.state["done"] and one.state["notes"] == "South: 435"
    assert any('Clicking "PivotTable"' in s for s in one.said)
    assert "5 steps" in one.page.numbers["text"]


def test_moving_the_mouse_while_the_sheet_opens(screen, monkeypatch):
    one = screen([finish()])
    opening = one.page.open_practice

    def bump(control):
        control.user_input()
        return opening(control)

    monkeypatch.setattr(one.page, "open_practice", bump)
    assert one.run() == "Done. All done."


def test_only_useful_buttons_show(screen):
    one = screen([finish()])
    page = one.page
    one.root.update()
    assert not page.halt.winfo_ismapped() and not page.fresh.winfo_ismapped() and page.welcome.winfo_ismapped()
    seen = []
    one.run(lambda _text: (one.root.update(), seen.append(page.halt.winfo_ismapped())))
    one.root.update()
    assert any(seen) and not page.halt.winfo_ismapped()
    assert page.fresh.winfo_ismapped() and not page.welcome.winfo_ismapped()


def test_questions_do_not_change_the_width(screen):
    """A question once widened the window, which wrapped the text again, without end."""
    one = screen([finish()])
    page = one.page
    page.write("A task", "you")
    one.root.update()
    width, end = one.root.winfo_width(), time.monotonic() + 8
    for i in range(12):
        page.tell("approve", "Allow this?\n" + "Click a control with a rather long name " * (1 + i % 4), "Allow once")
        for _ in range(8):
            one.root.update()
            time.sleep(0.01)
        assert one.root.winfo_width() == width
        page.tell("answered")
        one.root.update()
    assert time.monotonic() < end


def test_buttons_stay_on_screen(screen):
    one = screen([act("screenshot")], [act("left_click", coordinate="notes")], [finish()])
    bottoms = []

    def user(text):
        if text.startswith("Allow this?"):
            for _ in range(10):
                one.root.update()
                time.sleep(0.02)
            bottoms.append(one.page.halt.winfo_rooty() + one.page.halt.winfo_height())
            one.page.yes.invoke()

    one.run(user)
    assert bottoms and bottoms[0] < windows.screen_size()[1] - 40


def test_refusing_an_approval(screen):
    one = screen([act("screenshot")], [act("left_click", coordinate="notes")], [finish("blocked", "Not allowed.")])
    one.run(lambda t: one.page.no.invoke() if t.startswith("Allow this?") else None)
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
            one.page.entry.insert(0, "The sales one")
            one.page.send()

    one.run(user)
    assert "The sales one" in str(one.requests[-1]["messages"][-1])


def test_nothing_starts_without_consent(screen, monkeypatch):
    one = screen([finish()])
    one.page.agreed = False
    monkeypatch.setattr(doer.messagebox, "askokcancel", lambda *_a, **_k: False)
    one.page.start("Anything")
    assert not one.page.running and one.requests == []


def test_follow_up_and_steering(screen):
    one = screen(PIVOT[0], [finish(message="First.")], [act("screenshot")], [finish(message="Second.")],
                 before=lambda n: n == 3 and one.page.agent.add_note("In blue"))
    assert one.run() == "Done. First."
    assert one.run(command="Now the other one") == "Done. Second."
    text = str(one.requests[-1]["messages"])
    assert "Now the other one" in text and "In blue" in text and "First." in text


def test_files_and_undo(screen, tmp_path):
    folder = tmp_path / "notes"
    folder.mkdir()
    for n in range(3):
        (folder / f"n{n}.txt").write_text(f"note {n}")
    moves = [{"from": f"n{n}.txt", "to": f"2026\\note {n}.txt"} for n in range(3)]
    one = screen([call("list_files", path="")], [call("move_files", moves=moves)], [finish()])
    one.page.choice.set(doer.ANY)
    one.page.new_task()
    one.page.files.root = folder.resolve()  # test folders live in a place the real check refuses
    assert one.run(command="Sort these") == "Done. All done."
    assert sorted(p.name for p in (folder / "2026").iterdir()) == ["note 0.txt", "note 1.txt", "note 2.txt"]
    one.page.undo_files()
    assert sorted(p.name for p in folder.iterdir()) == ["n0.txt", "n1.txt", "n2.txt"]
    assert "Moved n0.txt" in one.page.log.path.read_text()


def button_spot(app, name):
    """Where a named button is, in screenshot pixels."""
    from screentutor import inspector

    automation, client = inspector._automation()
    window = automation.ElementFromHandle(inspector.open_windows(app)[0].window)
    found = window.FindFirst(4, automation.CreatePropertyCondition(30005, name))
    box = found.CurrentBoundingRectangle
    width, height = windows.screen_size()
    size = min(1920, 1080 * width // height)
    return [(box.left + box.right) // 2 * size // width, (box.top + box.bottom) // 2 * size // width]


def test_opens_and_uses_a_real_app(screen):
    from screentutor import inspector

    app = "calculatorapp.exe"
    if inspector.open_windows(app):
        pytest.skip("Calculator is already open")

    def press(*names):
        return lambda: [act("left_click", coordinate=button_spot(app, n)) for n in names]

    one = screen([call("open_app", name="Calculator")], [finish()])
    turns = [lambda: [call("open_app", name="Calculator")], press("Seven", "Plus", "Eight", "Equals"),
             lambda: [call("read_window")], lambda: [finish()]]
    one.page.client = scripted_client(turns, one.requests)
    one.page.choice.set(doer.ANY)
    one.page.new_task()
    asked = []

    def user(text):
        if text.startswith("Let it use"):
            asked.append(text.splitlines()[0])
            one.page.yes.invoke()

    try:
        assert one.run(user, 40, "Add 7 and 8") == "Done. All done."
        assert asked == ["Let it use Calculator?"], one.said
        automation, _ = inspector._automation()
        window = automation.ElementFromHandle(inspector.open_windows(app)[0].window)
        shown = window.FindFirst(4, automation.CreatePropertyCondition(30011, "CalculatorResults"))
        assert "15" in shown.CurrentName
        assert "Display is 15" in str(one.requests[-1]["messages"][-1])
    finally:
        for target in inspector.open_windows(app):
            windows.user32.PostMessageW(windows.wintypes.HWND(target.window), 0x0010, 0, 0)


def test_an_app_the_user_blocked(screen):
    one = screen([call("open_app", name="Calculator")], [finish("blocked", "No app.")])
    one.page.settings.blocked = ["calculator"]
    one.page.choice.set(doer.ANY)
    one.page.new_task()
    one.run()
    assert "blocked Calculator" in str(one.requests[-1]["messages"][-1])


def test_careful_mode_asks_every_time(screen):
    one = screen([act("left_click", coordinate="table"), act("left_click", coordinate="insert")], [finish()])
    one.page.settings.careful = True
    asked = []

    def user(text):
        if text.startswith("Allow this?"):
            asked.append(text)
            one.page.yes.invoke()

    one.run(user)
    assert len(asked) == 2 and "insert" in one.state["done"]


def test_look_only(screen):
    one = screen([act("screenshot")], [act("left_click", coordinate=[900, 500])], [finish(message="A sheet.")],
                 before=lambda n: as_user(windows.mouse_input(windows.MOVE, 3, 0, tag=0)))
    one.page.choice.set(doer.LOOK)
    one.page.new_task()
    before = windows.cursor()
    assert one.run(command="What is this?") == "Done. A sheet."  # the moving mouse did not hold it up
    assert abs(windows.cursor()[0] - before[0]) < 60 and not any("Clicking" in s for s in one.said)


def test_guide_saved_task_and_spending(screen, tmp_path, monkeypatch):
    one = screen(*PIVOT, [finish(message="Made a table.")])
    one.page.keep_task("Pivot", "Make a {kind} table")
    monkeypatch.setattr(doer.look, "ask_text", lambda *_a, **_k: "pivot")
    wanted = []
    one.page.start = wanted.append
    one.page.run_saved(one.page.settings.tasks["Pivot"])
    del one.page.start  # back to the real one
    assert wanted == ["Make a pivot table"]
    one.run(command=wanted[0])
    one.page.write_guide(tmp_path / "guide.md")
    text = (tmp_path / "guide.md").read_text("utf-8")
    assert text.startswith("# Make a pivot table") and "Click **PivotTable**" in text
    assert one.page.spending.this_month() == pytest.approx(4 * 0.0074)


def test_a_later_task_asks_first(screen):
    one = screen([act("screenshot")], [finish(message="Tidied.")])
    one.page.entry.insert(0, "")
    one.page.settings.later = [["2026-01-01T09:00:00", "Tidy up"]]

    def spin(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            one.root.update()
            time.sleep(0.01)

    spin(0.3)
    assert "Tidy up" in one.page.message["text"] and not one.page.running and one.requests == []
    one.page.yes.invoke()
    assert one.page.running
    spin(6)
    assert not one.page.running and "Tidied." in one.page.history.get("1.0", "end")
    assert one.page.settings.later == []


def test_settings_window(screen):
    one = screen([finish()])
    window = one.page.open_settings()
    boxes, save = window.boxes, window.save
    for box, text in zip(boxes, ("0", "2", "30", "WhatsApp, Slack")):
        box.delete(0, "end")
        box.insert(0, text)
    save.invoke()
    assert window.winfo_exists() and one.page.settings.dollars == 1.0  # 0 steps is not allowed
    boxes[0].insert(0, "6")
    save.invoke()
    loaded = doer.Settings.load()
    assert (loaded.steps, loaded.dollars, loaded.month_dollars) == (60, 2.0, 30.0)
    assert loaded.blocked == ["WhatsApp", "Slack"]


def test_the_free_ai_never_uses_the_screen(screen, monkeypatch):
    one = screen([finish()])
    one.page.settings.model = doer.local.MODEL
    one.page.agreed = False
    monkeypatch.setattr(doer.messagebox, "askokcancel", lambda *_a, **_k: pytest.fail("Nothing to agree to"))
    for choice in (doer.ANY, doer.PRACTICE, doer.LOOK):
        one.page.choice.set(choice)
        one.page.start("Anything")
        assert not one.page.running and "only works in the background" in one.page.message["text"]
    assert one.requests == []


def test_voice_fills_the_box_and_waits(screen, monkeypatch):
    one = screen([finish()])
    monkeypatch.setattr(doer.voice, "listen", lambda: "open my notes")
    one.page.listen()
    end = time.monotonic() + 2
    while one.page.listening and time.monotonic() < end:
        one.root.update()
        time.sleep(0.01)
    assert one.page.entry.get() == "open my notes" and not one.page.running


def test_refusing_an_app(screen):
    one = screen([call("open_app", name="Calculator")], [finish("blocked", "No app.")])
    one.page.choice.set(doer.ANY)
    one.page.new_task()
    one.run(lambda t: one.page.no.invoke() if t.startswith("Let it use") else None)
    assert "did not allow" in str(one.requests[-1]["messages"][-1])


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

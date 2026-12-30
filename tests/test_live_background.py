"""Background work on real windows with a scripted AI: pytest -m live. The mouse is never used."""

import subprocess
import sys
import time

import pytest

pytestmark = [pytest.mark.live, pytest.mark.skipif(sys.platform != "win32", reason="Windows only")]

import re  # noqa: E402

from fake_ai import act, call, finish, scripted_client  # noqa: E402
from test_live import press_stop_shortcut  # noqa: E402
from test_live_agent import new_root  # noqa: E402

from screentutor import doer, inspector, quiet, windows  # noqa: E402
from screentutor.app import App  # noqa: E402

windows.use_real_pixels()
CALCULATOR = "calculatorapp.exe"


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("SCREEN_TUTOR_HOME", str(tmp_path / "data"))


class NoTray:
    def __init__(self):
        self.states = []

    def start(self):
        pass

    close = start

    def set(self, state, _tip):
        if not self.states or self.states[-1] != state:
            self.states.append(state)


class NoEar:
    loaded = False

    def warm_up(self):
        self.loaded = True

    def close(self):
        self.loaded = False


class Hidden:
    """The app running out of sight, with the user's part played by `user`."""

    def __init__(self):
        with windows.keep_front():
            self.root = new_root()
            self.root.withdraw()
            self.requests, self.shown, self.fronts = [], [], set()
            tutor_app = App(self.root, None)
            self.page = doer.add_do_it_mode(self.root, tutor_app)
            self.tray = NoTray()
            self.quiet = quiet.Quiet(self.root, self.page, tutor_app, self.tray, NoEar())
        self.page.settings.background_ok = True

    def last(self):
        """The latest tool results, as the AI sees them."""
        return str(self.requests[-1]["messages"][-1]["content"]).replace("\\n", "\n").replace('\\"', '"')

    def spin(self, seconds, until=lambda: False, user=lambda _text: None):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            self.root.update()
            if self.quiet.popup.state() == "normal":
                text = self.quiet.popup.text["text"]
                if not self.shown or self.shown[-1] != text:
                    self.shown.append(text)
                    user(text)
            self.fronts.add(inspector.foreground())
            time.sleep(0.005)

    def say(self, words, turns, user=None, seconds=25):
        self.page.client = scripted_client(turns, self.requests)
        if self.page.agent:
            self.page.agent.client = self.page.client
        user = user or (lambda text: self.quiet.popup.yes.invoke() if text.startswith("Let it use") else None)
        self.quiet.on_heard(words, "")
        self.spin(seconds, lambda: not self.page.running, user)
        assert not self.page.running, self.shown
        self.spin(0.2)


@pytest.fixture
def hidden():
    one = Hidden()
    yield one
    one.quiet.quit()
    end = time.monotonic() + 0.4
    while time.monotonic() < end:
        try:
            one.root.update()
        except Exception:
            break


@pytest.fixture
def calculator():
    if any(w.title == "Calculator" for w in inspector.open_windows()):
        pytest.skip("Calculator is already open")
    yield
    for target in [w for w in inspector.open_windows() if w.title == "Calculator"]:  # also when minimised
        windows.user32.PostMessageW(windows.wintypes.HWND(target.window), 0x0010, 0, 0)
    time.sleep(0.5)


def ids(text, *names):
    return [int(re.search(rf'\[(\d+)\] button "{name}"', text)[1]) for name in names]


def test_starting_leaves_the_front_window_alone():
    front = inspector.foreground()
    one = Hidden()
    try:
        one.root.update()
        assert inspector.foreground() == front
    finally:
        one.page.close()
        one.root.destroy()


def test_a_sum_without_touching_the_mouse(hidden, calculator, monkeypatch):
    front, sent, places = inspector.foreground(), [], []
    monkeypatch.setattr(windows, "send", lambda *events: sent.append(events))

    def press():
        box = windows.wintypes.RECT()
        window = inspector.open_windows(CALCULATOR)[0].window
        windows.user32.GetWindowRect(windows.wintypes.HWND(window), windows.ctypes.byref(box))
        places.append(box.right)
        return [call("press", controls=ids(hidden.last(), "Seven", "Plus", "Eight", "Equals"))]

    began = time.monotonic()
    hidden.say("seven plus eight", [[call("open_app", name="Calculator")], press, [finish(message="It is 15.")]])
    print("whole task took", round(time.monotonic() - began, 2))
    assert "Display is 15" in hidden.last()
    assert hidden.shown[-1] == "Done. It is 15." and "Let it use Calculator?" in "".join(hidden.shown)
    assert places[0] < 0  # off the screen while it worked
    window = inspector.open_windows(CALCULATOR)[0].window
    box = windows.wintypes.RECT()
    windows.user32.GetWindowRect(windows.wintypes.HWND(window), windows.ctypes.byref(box))
    assert box.right > 0  # and put back afterwards
    assert sent == [] and inspector.foreground() == front
    assert hidden.root.state() == "withdrawn"
    assert "asking" in hidden.tray.states and hidden.tray.states[-1] == "ready"


def test_a_picture_of_a_covered_window(hidden, calculator):
    hidden.say("what does it show", [[call("open_app", name="Calculator")], [call("picture_of_window", window=1)],
                                     [finish()]])
    import base64
    import io

    from PIL import Image

    picture = hidden.requests[-1]["messages"][-1]["content"][0]["content"][1]
    image = Image.open(io.BytesIO(base64.b64decode(picture["source"]["data"])))
    assert image.width > 200 and len(set(image.convert("RGB").resize((60, 60)).get_flattened_data())) > 10


def test_minimising_it_halfway_does_not_stop_it(hidden, calculator):
    """As Win+D does. A minimised Store app no longer says which app it is."""
    def press():
        numbers = ids(hidden.last(), "Seven", "Plus", "Eight", "Equals")
        window = next(w.window for w in inspector.open_windows() if w.title == "Calculator")
        windows.user32.ShowWindow(windows.wintypes.HWND(window), 7)
        time.sleep(0.5)
        return [call("press", controls=numbers)]

    hidden.say("seven plus eight", [[call("open_app", name="Calculator")], press, [finish()]])
    assert "Display is 15" in hidden.last()


def test_a_minimised_app_is_used_and_minimised_again(hidden, calculator):
    hidden.say("open it", [[call("open_app", name="Calculator")], [finish()]])
    window = windows.wintypes.HWND(inspector.open_windows(CALCULATOR)[0].window)
    windows.user32.ShowWindow(window, 7)
    time.sleep(0.6)
    hidden.say("two plus two", [
        [call("open_app", name="Calculator")],
        lambda: [call("press", controls=ids(hidden.last(), "Two", "Plus", "Two", "Equals"))], [finish()]])
    assert "Display is 4" in hidden.last()
    assert windows.user32.IsIconic(window)


def test_showing_an_app_when_asked(hidden, calculator):
    hidden.say("show me the calculator", [[call("open_app", name="Calculator")], [call("show_window", window=1)],
                                          [finish()]])
    assert inspector.foreground() == inspector.open_windows(CALCULATOR)[0].window


@pytest.fixture
def form():
    """A window with a normal text box and a password box."""
    title = "Background test form"
    process = subprocess.Popen([sys.executable, "tests/live_window.py", title, "200"], stdout=subprocess.PIPE, text=True)
    while '"ready"' not in process.stdout.readline():
        pass
    yield title, process
    process.kill()


def test_filling_a_box_but_not_a_password(hidden, form, monkeypatch):
    title, _process = form
    target = next(w for w in inspector.open_windows() if w.title == title)
    hidden.page.allowed.add(target.pid)
    number = hidden.page.background.number(target.window)
    typed = {}

    def boxes():
        typed["all"] = [int(n) for n in re.findall(r'\[(\d+)\] edit', hidden.last())]
        return [call("fill", control=n, text="Hello") for n in typed["all"][:1]]

    hidden.say("fill it in", [[call("look_at_window", window=number)], boxes,
                              lambda: [call("fill", control=typed["all"][1], text="secret")], [finish()]])
    everything = str(hidden.requests[-1]["messages"])
    assert "Hello" in everything and "passwords yourself" in everything
    assert len(typed["all"]) == 2, everything


def test_stop_works_in_the_background(hidden):
    """Pressed 15 times, each during a long wait, and timed."""
    times = []
    for _ in range(15):
        began = []

        def slow():
            began.append(time.monotonic())
            press_stop_shortcut()
            return [act("wait", duration=3)]

        hidden.say("anything", [slow, [finish()]])
        times.append(round(time.monotonic() - began[0] - 0.2, 2))  # say itself takes 0.2 seconds more
        assert hidden.shown[-1] == "Stopped. You pressed Ctrl+Alt+Q.", times
    print("stop took", times)
    assert max(times) < 0.5


def test_a_spoken_answer(hidden):
    def user(text):
        if text.startswith("Which folder?"):
            hidden.quiet.on_heard("the school one", "")

    hidden.say("sort it", [[call("ask_user", question="Which folder?")], [finish()]], user)
    assert "the school one" in hidden.last()


def test_saying_yes_is_not_enough_but_no_is(hidden):
    steps = []

    def user(text):
        if text.startswith("Open this"):
            steps.append(text)
            hidden.quiet.on_heard("Yes." if len(steps) == 1 else "No.", "")

    hidden.say("open it", [[call("open_link", url="https://a.example/")], [finish("blocked", "Not opened.")]], user)
    assert len(steps) == 2 and any("press the button" in s for s in hidden.shown)
    assert "did not allow" in hidden.last()


def test_first_use_asks_for_consent(hidden):
    hidden.page.settings.background_ok = False
    hidden.quiet.on_heard("sort my files", "")
    hidden.spin(0.2)
    assert "sent to Anthropic" in hidden.shown[-1] and not hidden.page.running
    hidden.quiet.popup.no.invoke()
    hidden.spin(0.2)
    assert not hidden.page.running and hidden.requests == []


def test_the_free_ai_needs_no_consent(hidden, monkeypatch):
    replies = iter([doer.local.Reply([doer.local.Call("finish", {"status": "done", "message": "Hello."})], "tool_use", 9)])
    monkeypatch.setattr(doer.local, "think", lambda *_a: next(replies))
    hidden.page.settings.background_ok, hidden.page.settings.model = False, doer.local.MODEL
    hidden.say("say hello", [])
    assert any("Hello." in s for s in hidden.shown) and hidden.requests == []
    assert hidden.page.settings.background_ok is False  # Claude would still ask


def test_the_free_ai_presses_by_name(hidden, calculator, monkeypatch):
    def use(name, /, **values):
        return doer.local.Reply([doer.local.Call(name, values)], "tool_use", 9)

    replies = iter([use("open_app", name="Calculator"), use("press", window=1, names=["Seven", "Plus", "Banana"]),
                    use("press", window=1, names=["seven", "Plus", "Eight", "Equals"]),
                    use("finish", status="done", message="15")])
    answers = []

    def think(_system, _tools, messages, _stopped):
        answers.append(str(messages[-1]["content"]))
        return next(replies)

    monkeypatch.setattr(doer.local, "think", think)
    monkeypatch.setattr(doer.local, "loaded", lambda: True)
    hidden.page.settings.model = doer.local.MODEL
    hidden.say("seven plus eight", [])
    assert 'has no "Banana"' in answers[2]
    assert "Display is 15" in answers[3]  # not 715, so the wrong list pressed nothing


def test_the_mouse_needs_its_own_yes(hidden):
    hidden.say("draw", [[call("use_mouse", reason="Draw a line")], [act("screenshot")], [finish()]],
               lambda text: hidden.quiet.popup.no.invoke() if "Pictures of your whole" in text else None)
    assert "off limits" in str(hidden.requests[-1]["messages"][-1])


def test_popups_never_take_the_keyboard(hidden):
    front = inspector.foreground()
    hidden.quiet.popup.ask("Allow this?", lambda _yes: None)
    hidden.spin(0.4)
    assert hidden.quiet.popup.state() == "normal" and inspector.foreground() == front
    left, top, right, bottom = windows.work_area()
    popup = hidden.quiet.popup
    assert popup.winfo_rootx() + popup.winfo_width() <= right and popup.winfo_rooty() + popup.winfo_height() <= bottom


def test_hold_to_talk_and_the_tray():
    from screentutor.tray import Tray

    events = []

    class FakeRecording:
        def finish(self):
            return "sound.wav"

        def drop(self):
            events.append(("dropped",))

    tray = Tray(lambda *event: events.append(event), FakeRecording)
    tray.start()
    assert tray.ready.wait(5) and events == []
    keys = ("ctrl", "alt")
    for hold in (0.7, 0.1):
        windows.send(*(windows.key_input(k) for k in keys), windows.key_input("v"))
        time.sleep(hold)
        windows.send(windows.key_input("v", up=True), *(windows.key_input(k, up=True) for k in keys))
        time.sleep(0.4)
    tray.set("working", "Busy")
    tray.close()
    assert not tray.is_alive()
    assert events[:2] == [("listening",), ("recorded", "sound.wav")]
    assert events[2:4] == [("listening",), ("dropped",)] and events[4][0] == "problem"


def test_the_ear_hears(tmp_path):
    from screentutor.voice import Ear, Speaker

    speaker, ear = Speaker(), Ear()
    speaker.say("Which of my notes mention the French revolution", tmp_path / "a.wav")
    speaker.process.wait(20)
    ear.warm_up()
    began = time.monotonic()
    assert "french revolution" in ear.hear(tmp_path / "a.wav").lower()
    print("heard in", round(time.monotonic() - began, 2))
    assert "french" in ear.hear(tmp_path / "a.wav").lower()  # and again with the same helper
    (tmp_path / "bad.wav").write_bytes(b"nothing")
    assert ear.hear(tmp_path / "bad.wav") == ""
    ear.close()


class NoWaker:
    on = False

    def start(self):
        self.on = True

    def close(self):
        self.on = False


def test_its_name_starts_a_command_but_never_approves(hidden, monkeypatch):
    app, page = hidden.quiet, hidden.page
    app.waker, beeps, commands = NoWaker(), [], []
    monkeypatch.setattr(quiet.winsound, "Beep", lambda *tone: beeps.append(tone))
    monkeypatch.setattr(app, "_begin", commands.append)
    app.on_menu(quiet.LISTEN)
    assert app.waker.on and app.tray.listening and doer.Settings.load().listen

    app.events.put(("woke", True))
    hidden.spin(0.3)
    assert beeps and app.hearing and hidden.tray.states[-1] == "listening"
    app.events.put(("spoken", "open calculator"))
    hidden.spin(0.2)
    assert commands == ["open calculator"] and not app.hearing

    app.on_woke(True)
    app.on_listening()  # the keys are pressed before the command
    app.on_spoken("said to the keys")
    assert commands == ["open calculator"]
    app.on_heard("said to the keys", "")
    assert commands[-1] == "said to the keys"

    page.asking = "approve"
    monkeypatch.setattr(page, "answer", lambda value: pytest.fail("speech must not approve"))
    app.on_woke(False)
    app.on_spoken("yes")
    page.asking = ""

    app.on_woke(True)
    app.on_deaf("No microphone was found.")
    assert not app.hearing and "No microphone" in app.popup.text["text"]
    app.on_menu(quiet.LISTEN)
    assert not app.waker.on and not doer.Settings.load().listen


def test_the_hold_to_talk_helper_is_loaded_only_around_use(hidden, monkeypatch):
    monkeypatch.setattr(quiet, "EAR_SECONDS", 0.5)
    app = hidden.quiet
    hidden.spin(0.2)
    assert not app.ear.loaded
    app.on_listening()
    hidden.spin(0.2)
    assert app.ear.loaded
    app.on_problem("Too short.")
    hidden.spin(0.2)
    assert app.ear.loaded
    hidden.spin(0.6)
    assert not app.ear.loaded

import pytest

from screentutor import driver as module
from screentutor.control import Paused, RunControl, Stopped
from screentutor.driver import Driver, Refused, parse_keys
from screentutor.policy import Target

SAFE = Target(pid=7, app="notes.exe", window=5, name="Insert", kind="button")
FIELD = Target(pid=7, app="notes.exe", window=5, name="Notes", kind="edit")
RISKY = Target(pid=7, app="notes.exe", window=5, name="Delete", kind="button")
OTHER = Target(pid=8, app="mail.exe", window=6, name="Inbox", kind="button")


class Watch:
    seen = 0
    works = True

    def confirm_seen(self, _count):
        return self.works


@pytest.fixture
def desk(monkeypatch):
    """A driver with Windows replaced by a list of sent events."""

    class Desk:
        control, watch, sent, target, front = RunControl(), Watch(), [], SAFE, 5
        after = None  # called after each event

        def send(self, *events):
            for event in events:
                if event.type == 0:
                    self.sent.append(("mouse", event.u.mouse.flags))
                else:
                    key = event.u.key
                    self.sent.append(("key", key.vk or chr(key.scan), "up" if key.flags & 2 else "down"))
                if self.after:
                    self.after(self.sent)
            return True

        def held(self):
            keys = [e[1] for e in self.sent if e[0] == "key" and e[2] == "down"]
            for event in self.sent:
                if event[0] == "key" and event[2] == "up":
                    keys.remove(event[1])
            flags = [e[1] for e in self.sent if e[0] == "mouse"]
            return keys + ["button"] * (flags.count(2) - flags.count(4))

    desk = Desk()
    desk.control, desk.watch, desk.sent = RunControl(), Watch(), []
    monkeypatch.setattr(module.windows, "send", desk.send)
    monkeypatch.setattr(module.windows, "screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(module.windows, "buttons_swapped", lambda: False)
    monkeypatch.setattr(module.windows, "bring_back", lambda _window: None)
    monkeypatch.setattr(module.inspector, "at_point", lambda _x, _y: desk.target)
    monkeypatch.setattr(module.inspector, "at_focus", lambda: desk.target)
    monkeypatch.setattr(module.inspector, "foreground", lambda: desk.front)
    desk.driver = Driver(desk.control, desk.watch, {7})
    return desk


def clicks(desk):
    return sum(1 for e in desk.sent if e == ("mouse", 2))


def test_click(desk):
    desk.driver.click((100, 100))
    assert clicks(desk) == 1 and not desk.held()


def test_swapped_buttons_still_left_click(desk, monkeypatch):
    monkeypatch.setattr(module.windows, "buttons_swapped", lambda: True)
    desk.driver.click((100, 100))
    assert ("mouse", 0x0008) in desk.sent and clicks(desk) == 0


def test_other_apps_get_nothing_at_all(desk):
    desk.target = OTHER
    for act in (lambda d: d.click((1, 1)), lambda d: d.move((1, 1)), lambda d: d.type("x"),
                lambda d: d.key("a"), lambda d: d.scroll((1, 1), "down", 1), lambda d: d.drag((1, 1), (9, 9))):
        with pytest.raises(Refused):
            act(desk.driver)
    assert desk.sent == []


def test_risky_click_needs_a_yes(desk):
    desk.target = RISKY
    with pytest.raises(Refused, match="did not allow"):
        desk.driver.click((1, 1))
    assert clicks(desk) == 0
    desk.driver.approve = lambda *_: True
    desk.driver.click((1, 1))
    assert clicks(desk) == 1


def test_approval_does_not_cover_a_different_control(desk):
    desk.target = RISKY
    asked = []

    def approve(_action, target, _reason):
        asked.append(target.name)
        desk.target = Target(pid=7, app="notes.exe", window=5, name="Send", kind="button")
        return len(asked) == 1

    desk.driver.approve = approve
    with pytest.raises(Refused):
        desk.driver.click((1, 1))
    assert asked == ["Delete", "Send"] and clicks(desk) == 0


@pytest.mark.parametrize("interrupt, error", [("stop", Stopped), ("user_input", Paused)])
def test_interrupted_drag_lets_go(desk, interrupt, error):
    desk.after = lambda sent: getattr(desk.control, interrupt)() if len(sent) == 6 else None
    with pytest.raises(error):
        desk.driver.drag((10, 10), (500, 500))
    assert not desk.held() and len(desk.sent) == 7  # the only extra event is the release


def test_stop_during_a_shortcut_lets_go(desk):
    desk.target = FIELD
    desk.after = lambda sent: desk.control.stop() if len(sent) == 1 else None
    with pytest.raises(Stopped):
        desk.driver.key("ctrl+c")
    assert not desk.held() and ("key", ord("C"), "down") not in desk.sent


def test_typing_stops_when_another_window_takes_the_keyboard(desk):
    desk.target = FIELD
    desk.after = lambda sent: setattr(desk, "front", 6) if len(sent) == 4 else None
    with pytest.raises(Refused, match="Another window"):
        desk.driver.type("abcdef")
    assert len(desk.sent) == 4


def test_new_line_in_chat_asks_before_sending(desk):
    desk.target = Target(pid=7, app="slack.exe", window=5, name="Message", kind="edit")
    with pytest.raises(Refused):
        desk.driver.type("hi\nthere")
    assert "".join(e[1] for e in desk.sent if e[2] == "down") == "hi"


def test_broken_watcher_stops_the_task(desk):
    desk.watch.works = False
    with pytest.raises(Stopped):
        desk.driver.click((1, 1))
    assert clicks(desk) == 0


def test_limits(desk):
    d = desk.driver
    for act in (lambda: d.click((-1, 5)), lambda: d.click((1920, 5)), lambda: d.wait(11), lambda: d.wait(-1),
                lambda: d.scroll((1, 1), "down", 21), lambda: d.key("a", 21), lambda: d.type("x" * 2001),
                lambda: d.type("\x1b"), lambda: d.key("win+r"), lambda: d.key("nope")):
        with pytest.raises(Refused):
            act()
    assert desk.sent == []


def test_key_names_and_order():
    assert parse_keys("Shift+Control+Return") == ["ctrl", "shift", "enter"]

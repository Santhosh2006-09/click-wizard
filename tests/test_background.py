import pytest
from fake_ai import act, call, finish, scripted_client
from PIL import Image

from screentutor import background as b
from screentutor.agent import Agent, picture_block
from screentutor.background import BACKGROUND_TOOLS, Background, changes, label, ways
from screentutor.control import RunControl
from screentutor.driver import Refused

BUTTON, EDIT, TAB, LIST_ITEM, GROUP = 50000, 50004, 50019, 50007, 50026


def control(kind, name="", **more):
    return {b.KIND: kind, b.NAME: name, b.ENABLED: True} | {getattr(b, k): v for k, v in more.items()}


def test_labels():
    assert label(control(BUTTON, "Save", CAN_INVOKE=True)) == 'button "Save"'
    assert label(control(EDIT, "Name", CAN_SET=True, VALUE="Ann")) == 'edit "Name" = "Ann" (can be filled)'
    assert label(control(EDIT, "Name", CAN_SET=True, READ_ONLY=True, VALUE="Ann")) == 'edit "Name" = "Ann"'
    assert label(control(TAB, "View", CAN_SELECT=True, SELECTED=True)) == 'tab item "View" (selected)'
    assert label(control(BUTTON, "Go", CAN_INVOKE=True) | {b.ENABLED: False}) == 'button "Go" (disabled)'
    assert label(control(GROUP, "Box")) == "" and label(control(BUTTON)) == ""


def test_a_password_is_never_shown():
    text = label(control(EDIT, "Password", CAN_SET=True, VALUE="hunter2", PASSWORD=True))
    assert "hunter2" not in text and "off limits" in text


def test_list_items_are_selected_rather_than_opened():
    assert ways(control(LIST_ITEM, CAN_INVOKE=True, CAN_SELECT=True))[0] == "select"
    assert ways(control(BUTTON, CAN_INVOKE=True, CAN_EXPAND=True))[0] == "invoke"
    assert ways(control(GROUP)) == []


def test_changes():
    assert changes({1: "a"}, {1: "a"}) == "Nothing visible changed."
    assert changes({1: "a", 2: "b"}, {1: "c"}) == "Changed:\n[1] c\n1 controls are gone."


@pytest.mark.parametrize("url", ["file:///C:/x", "javascript:alert(1)", "https://good.example@evil.example/", "http://a b",
                                 "https://x.example/" + "a" * 600, "ms-settings:privacy", 'https://x/"'])
def test_only_plain_links_open(url):
    asked = []
    with pytest.raises(Refused, match="plain web"):
        Background(approve=asked.append).open_link(url)
    assert asked == []


def test_links_ask_first(monkeypatch):
    opened, back = [], Background(approve=lambda question: "https://a.example/b?c=1" in question and allowed)
    monkeypatch.setattr(b.os, "startfile", opened.append)
    back.driver = type("D", (), {"control": RunControl()})
    allowed = False
    with pytest.raises(Refused):
        back.open_link("https://a.example/b?c=1")
    allowed = True
    back.open_link("https://a.example/b?c=1")
    assert opened == ["https://a.example/b?c=1"]


class QuietDriver:
    in_background, look_only = True, False

    def __init__(self):
        self.control, self.did = RunControl(), []
        self.control.shares_mouse = False
        self.control.QUIET_SECONDS = 0.05

    def screenshot(self):
        self.did.append("screenshot")
        return Image.new("RGB", (8, 8))


def run(*turns, allow=False):
    driver, requests, asked = QuietDriver(), [], []

    def allow_mouse(reason):
        asked.append(reason)
        driver.control.shares_mouse = allow
        return allow

    back = Background(allow_mouse)
    back.driver = driver
    agent = Agent(driver, driver.control, "", lambda _q: "", client=scripted_client(turns, requests))
    tools = {t["name"]: (t, getattr(back, t["name"])) for t in BACKGROUND_TOOLS}
    tools["picture_of_window"] = (tools["picture_of_window"][0], lambda window: [picture_block(driver.screenshot())])
    agent.use(tools, in_background=True)
    return agent.run("Do it"), driver, requests, asked


def test_the_screen_stays_private_until_allowed():
    outcome, driver, requests, _ = run([act("screenshot")], [act("left_click", coordinate=[1, 1])], [finish()])
    assert outcome.status == "done" and driver.did == []
    assert "off limits until the user allows" in str(requests[1]["messages"][-1])
    assert "off limits until the user allows" in str(requests[2]["messages"][-1])


def test_the_mouse_can_be_allowed_or_not():
    _, driver, requests, asked = run([call("use_mouse", reason="Draw a line")], [act("screenshot")], [finish()], allow=True)
    assert asked == ["Draw a line"] and driver.did == ["screenshot"]
    _, driver, requests, _ = run([call("use_mouse", reason="Draw")], [act("screenshot")], [finish()])
    assert driver.did == [] and "keep the mouse" in str(requests[1]["messages"][-1])


def test_the_user_can_keep_working_meanwhile():
    def busy():
        return [call("ask_user", question="Which?")]

    driver_input = []
    outcome, driver, requests, _ = run(busy, lambda: driver_input.append(1) or [finish()])
    assert outcome.status == "done"
    driver.control.user_input()
    driver.control.check()  # moving the mouse does not pause background work
    with driver.control.user_turn():
        driver.control.user_input()


def test_request_is_quick_and_says_how_to_work():
    _, _, requests, _ = run([finish()])
    assert requests[0]["output_config"] == {"effort": "low"}
    assert "out of sight" in requests[0]["system"][0]["text"]
    assert "Start with a screenshot" not in requests[0]["system"][0]["text"]


def test_a_window_picture_reaches_the_ai():
    _, _, requests, _ = run([call("picture_of_window", window=1)], [finish()])
    assert requests[1]["messages"][-1]["content"][0]["content"][0]["type"] == "image"


def test_unknown_numbers():
    back = Background()
    for use in (lambda: back.look_at_window(1), lambda: back.look_at_window(0), lambda: back.fill(3, "x"),
                lambda: back.press([9]), lambda: back.press([])):
        with pytest.raises((Refused, AttributeError)) as error:
            use()
        assert error.type is Refused

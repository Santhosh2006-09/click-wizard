import pytest

from screentutor.policy import Action, Decision, Target, decide

RUN, ASK, REFUSE = Decision.RUN, Decision.ASK, Decision.REFUSE
APP, OWN = 100, 1


def verdict(act="click", text="", /, **target):
    values = {"pid": APP, "app": "excel.exe", "window": 5, "name": "Insert", "kind": "button", **target}
    return decide(Action(act, text), Target(**values), {APP}, OWN).decision


def test_ordinary_work_runs():
    assert verdict() is RUN
    assert verdict("type", "hello", kind="edit", name="Notes") is RUN
    assert verdict("scroll", name="", kind="") is RUN
    assert verdict("key", "ctrl+c", kind="edit") is RUN


@pytest.mark.parametrize("kind", ["click", "double_click", "right_click", "drag", "move", "scroll", "type", "key"])
@pytest.mark.parametrize("target", [
    {"pid": OWN}, {"pid": 0}, {"elevated": True}, {"password": True},
    {"app": "powershell.exe"}, {"app": "consent.exe"}, {"app": "sechealthui.exe"},
    {"app": "python.exe", "window_class": "ConsoleWindowClass"},
    {"app": "explorer.exe", "window_class": "#32770", "title": "Run"},
    {"app": "explorer.exe", "window_class": "Shell_TrayWnd"}, {"app": "searchhost.exe"},
    {"app": "applicationframehost.exe"},
])
def test_off_limits_targets_are_always_refused(kind, target):
    assert verdict(kind, "a", **target) is REFUSE


@pytest.mark.parametrize("kind", ["click", "drag", "move", "scroll", "type", "key"])
def test_a_new_app_needs_the_users_yes(kind):
    assert verdict(kind, "a", pid=200) is Decision.ASK_APP
    target = Target(pid=200, app="excel.exe", window=5, name="Insert", kind="button")
    assert decide(Action("click"), target, {"excel.exe"}, OWN).decision is RUN


@pytest.mark.parametrize("app", ["cmd.exe", "consent.exe", "searchhost.exe"])
def test_allowing_a_name_does_not_unlock_a_blocked_app(app):
    target = Target(pid=7, app=app, window=5, name="x", kind="button")
    assert decide(Action("click"), target, {app}, OWN).decision is REFUSE


def test_allowing_a_blocked_app_does_not_unlock_it():
    target = Target(pid=7, app="cmd.exe", window=5, name="x", kind="button")
    assert decide(Action("click"), target, {7}, OWN).decision is REFUSE


@pytest.mark.parametrize("name", ["Pay now", "Buy", "Place your order", "Windows Security", "Checkout"])
def test_payments_and_security_are_refused(name):
    assert verdict(name=name) is REFUSE
    assert verdict("key", "enter", name=name) is REFUSE


@pytest.mark.parametrize("name", ["Delete", "Send", "Submit form", "Install", "Don't save", "I agree", "Post", "Yes"])
def test_risky_buttons_ask(name):
    assert verdict(name=name) is ASK
    assert verdict("key", "space", name=name) is ASK


@pytest.mark.parametrize("name", ["Sender list", "Postcode", "Payload", "Buyer", "Closed deals"])
def test_similar_words_do_not_ask(name):
    assert verdict(name=name) is RUN


def test_unknown_controls_ask():
    assert verdict(name="") is ASK
    assert verdict(kind="") is ASK
    assert verdict("type", "x", kind="") is ASK


@pytest.mark.parametrize("app, combo, expected", [
    ("excel.exe", "enter", RUN), ("chrome.exe", "enter", ASK), ("explorer.exe", "delete", ASK),
    ("excel.exe", "delete", RUN), ("excel.exe", "ctrl+s", ASK), ("excel.exe", "alt+f4", ASK),
    ("excel.exe", "alt+tab", REFUSE), ("excel.exe", "win+r", REFUSE), ("excel.exe", "ctrl+shift+esc", REFUSE),
    ("excel.exe", "alt+shift+tab", REFUSE), ("excel.exe", "ctrl+alt+tab", REFUSE),
    ("excel.exe", "ctrl+shift+enter", ASK),
])
def test_keys(app, combo, expected):
    assert verdict("key", combo, app=app, kind="edit", name="Cell") is expected

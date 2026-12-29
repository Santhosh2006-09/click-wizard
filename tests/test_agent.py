import threading

import pytest
from fake_ai import act, call, finish, scripted_client
from PIL import Image

from screentutor.agent import Agent, AgentError, Limits
from screentutor.control import Paused, RunControl
from screentutor.driver import Refused


class FakeDriver:
    def __init__(self, control):
        self.control, self.did, self.on_click = control, [], None
        self.in_background = False

    def screenshot(self):
        self.did.append("screenshot")
        return Image.new("RGB", (64, 36))

    def zoom(self, region):
        self.did.append(("zoom", region))
        return Image.new("RGB", (64, 36))

    def cursor(self):
        return 7, 8

    def click(self, point, button, count, modifiers):
        self.control.check()
        self.did.append(("click", tuple(point), button, count, modifiers))
        if self.on_click:
            self.on_click()

    def type(self, text):
        self.did.append(("type", text))

    def key(self, combo, repeat):
        self.did.append(("key", combo, repeat))


@pytest.fixture
def world():
    class World:
        def run(self, *turns, answer="yes", **options):
            before = options.pop("before", None)
            usage = options.pop("usage", None)
            self.agent = Agent(self.driver, self.control, "Notepad", lambda q: self.asked.append(q) or answer,
                               client=scripted_client(turns, self.requests, usage, before), **options)
            return self.agent.run("Write a note")

    world = World()
    world.control = RunControl()
    world.control.QUIET_SECONDS = 0.05
    world.driver, world.requests, world.asked = FakeDriver(world.control), [], []
    return world


def results(world, request=-1):
    return world.requests[request]["messages"][-1]["content"]


def test_a_whole_task(world):
    outcome = world.run([act("screenshot")],
                        [act("left_click", coordinate=[10, 20]), act("type", text="hi"), act("key", text="ctrl+a")],
                        [finish(message="Wrote it.")])
    assert (outcome.status, outcome.message, outcome.steps) == ("done", "Wrote it.", 3)
    assert world.driver.did == ["screenshot", ("click", (10, 20), "left", 1, []), ("type", "hi"), ("key", "ctrl+a", 1)]
    # 100 in, 50 out, 1000 written to the cache and 5000 read from it, three times
    assert outcome.cost == pytest.approx(3 * (400 + 1000 + 5000 + 1000) / 1_000_000)


def test_request_shape(world):
    world.run([act("screenshot")], [finish()])
    first, second = world.requests
    computer = next(t for t in first["tools"] if t["type"] == "computer_toolset_20260801")
    assert {n for n, c in computer["configs"].items() if not c.get("enabled", True)} == {
        "hold_key", "left_mouse_down", "left_mouse_up"}
    assert "Notepad" in first["system"][0]["text"]
    assert results(world)[0]["toolset_name"] == "computer"
    assert results(world)[0]["content"][0]["type"] == "image"
    assert second["messages"][0] == first["messages"][0]  # history is only ever added to


def test_click_options(world):
    world.run([act("double_click", coordinate=[1, 2]), act("left_click", text="ctrl+shift"),
               act("right_click", coordinate=[3, 4])], [finish()])
    assert world.driver.did == [("click", (1, 2), "left", 2, []), ("click", (7, 8), "left", 1, ["ctrl", "shift"]),
                                ("click", (3, 4), "right", 1, [])]


def test_after_a_refusal_the_rest_of_the_turn_is_skipped(world):
    def refuse():
        raise Refused("Type passwords yourself.")

    world.driver.on_click = refuse
    world.run([act("left_click", coordinate=[1, 2]), act("type", text="secret")], [finish("blocked", "No.")])
    first, second = results(world)
    assert first["is_error"] and "passwords" in str(first["content"])
    assert second["is_error"] and "Not executed" in second["content"]
    assert ("type", "secret") not in world.driver.did


def test_stop_during_an_action_ends_everything(world):
    world.driver.on_click = lambda: world.control.stop("You pressed Ctrl+Alt+Q.")
    outcome = world.run([act("left_click", coordinate=[1, 2]), act("type", text="more")])
    assert (outcome.status, outcome.message) == ("stopped", "You pressed Ctrl+Alt+Q.")
    assert len(world.driver.did) == 1 and len(world.requests) == 1


def test_stop_while_the_ai_is_thinking(world):
    outcome = world.run([act("left_click", coordinate=[1, 2])], before=lambda _n: world.control.stop())
    assert outcome.status == "stopped" and world.driver.did == [] and outcome.cost > 0


def test_takeover_makes_the_ai_look_again(world):
    waited = []

    def user():
        world.control.user_input()
        threading.Timer(0.1, world.control.resume).start()
        raise Paused()

    world.driver.on_click = user
    outcome = world.run([act("left_click", coordinate=[1, 2]), act("type", text="old plan")], [finish()],
                        waiting=lambda: waited.append(True))
    assert outcome.status == "done" and waited
    assert "Take a new screenshot" in results(world)[0]["content"]
    assert ("type", "old plan") not in world.driver.did


def test_questions_go_to_the_user(world):
    world.run([call("ask_user", question="Which one?")], [finish()], answer="The blue one")
    assert world.asked == ["Which one?"] and "The blue one" in results(world)[0]["content"]


def test_step_limit(world):
    outcome = world.run(*[[act("screenshot")]] * 9, limits=Limits(steps=3))
    assert outcome.status == "stopped" and "3 steps" in outcome.message and len(world.requests) == 3


def test_spending_limit_is_not_crossed(world):
    usage = {"input_tokens": 0, "output_tokens": 10_000, "cache_creation_input_tokens": 0,
             "cache_read_input_tokens": 0}  # $0.20 a step
    outcome = world.run(*[[act("screenshot")]] * 9, usage=usage, limits=Limits(dollars=0.5))
    assert outcome.status == "stopped" and "$0.50" in outcome.message and outcome.cost == pytest.approx(0.4)


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_incomplete_answers_are_never_run(world, stop):
    outcome = world.run(([act("left_click", coordinate=[1, 2])], stop))
    assert outcome.status == "blocked" and world.driver.did == []


def test_talking_without_acting_gets_one_reminder(world):
    outcome = world.run([{"type": "text", "text": "Hello"}], [{"type": "text", "text": "I cannot."}])
    assert (outcome.status, outcome.message, outcome.steps) == ("blocked", "I cannot.", 2)


@pytest.mark.parametrize("code, message", [(401, "API key"), (429, "Too many"), (500, "error")])
def test_service_problems_are_explained(world, code, message):
    with pytest.raises(AgentError, match=message):
        world.run(code)


def test_unknown_price_is_refused(world):
    with pytest.raises(AgentError, match="spending limit"):
        world.run([finish()], model="some-new-model")


def test_a_new_instruction_replaces_the_old_plan(world):
    world.driver.on_click = lambda: world.agent.add_note("Use the blue one")
    outcome = world.run([act("left_click", coordinate=[1, 2]), act("type", text="old plan")], [finish()])
    first, second, note = results(world)
    assert not first.get("is_error") and "new instruction" in second["content"]
    assert note == {"type": "text", "text": "Use the blue one"}
    assert outcome.status == "done" and ("type", "old plan") not in world.driver.did


def test_an_instruction_during_the_last_reply_keeps_it_going(world):
    world.run([act("screenshot")], [finish()], [finish(message="Both done.")],
              before=lambda n: n == 2 and world.agent.add_note("One more thing"))
    assert len(world.requests) == 3 and results(world)[-1]["text"] == "One more thing"


def test_a_follow_up_keeps_the_conversation(world):
    world.run([act("screenshot")], [finish()], [finish(message="Again.")])
    before = world.requests[-1]["messages"]
    outcome = world.agent.run("Now make it bold")
    after = world.requests[-1]["messages"]
    assert outcome.message == "Again." and outcome.steps == 1
    assert after[:len(before)] == before  # nothing sent earlier has changed
    assert [part["type"] for part in after[-1]["content"]] == ["tool_result", "text"]


def test_a_follow_up_after_stop_answers_every_request(world):
    world.driver.on_click = lambda: world.control.stop()
    world.run([act("left_click", coordinate=[1, 2]), act("type", text="more")], [finish()])
    world.agent.control = world.driver.control = RunControl()
    world.agent.run("Carry on")
    content = results(world)
    assert [part["type"] for part in content] == ["tool_result", "tool_result", "text"]
    assert all(part["toolset_name"] == "computer" for part in content[:2])


def test_more_tools(world):
    def broken():
        raise PermissionError(13, "Access is denied")

    tool = {"name": "list_files", "description": "x", "input_schema": {"type": "object", "properties": {}}}
    extra = {"list_files": (tool, lambda: "a.txt"), "make_folder": ({**tool, "name": "make_folder"}, broken)}
    world.control.user_input()  # file work does not need the mouse, so this does not hold it up
    outcome = world.run([call("list_files"), call("make_folder")], [finish()], extra=extra)
    good, bad = results(world)
    assert good["content"] == "a.txt" and bad["is_error"] and "Access is denied" in bad["content"]
    assert outcome.status == "done" and "open_app" in world.requests[0]["system"][0]["text"]


def test_a_long_break_counts_the_whole_history_against_the_limit(world):
    world.run([finish()], [finish()], limits=Limits(dollars=0.5))
    world.agent.context, world.agent.last_reply = 200_000, world.agent.last_reply - 1000  # about $1
    outcome = world.agent.run("More")
    assert "spending limit" in outcome.message and len(world.requests) == 1


def test_a_full_conversation_stops(world):
    world.run([finish()], [finish()])
    world.agent.pictures = 30_000_000
    assert "New task" in world.agent.run("More").message


def test_look_only_offers_no_way_to_act(world):
    outcome = world.run([act("screenshot"), act("left_click", coordinate=[1, 2])], [finish(message="A chart.")],
                        look_only=True)
    computer = next(t for t in world.requests[0]["tools"] if t["type"] == "computer_toolset_20260801")
    off = {n for n, c in computer["configs"].items() if not c.get("enabled", True)}
    assert {"left_click", "type", "key", "left_click_drag", "scroll"} <= off and "screenshot" not in off
    assert outcome.status == "done" and world.driver.did == ["screenshot"]


def test_monthly_limit(world):
    world.run([finish()], [finish()])
    spent = []
    world.agent.spent, world.agent.left = spent.append, lambda: 0.0
    assert "monthly" in world.agent.run("More").message and len(world.requests) == 1
    world.agent.left = lambda: 5.0
    world.agent.run("More")
    assert spent == [pytest.approx(0.0074)]


def test_no_credit_is_said_plainly(world):
    with pytest.raises(AgentError, match="no API credit"):
        world.run("Your credit balance is too low to access the Anthropic API.")

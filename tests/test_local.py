"""The free AI, played by a small stand-in for Ollama on this PC."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_agent import FakeDriver

from screentutor import local
from screentutor.agent import Agent, AgentError
from screentutor.background import BACKGROUND_TOOLS
from screentutor.control import RunControl
from screentutor.files import FILE_TOOLS

TOOLS = {tool["name"]: tool["input_schema"] for tool in BACKGROUND_TOOLS + FILE_TOOLS}


def use(name, **values):
    return {"function": {"name": name, "arguments": values}}


def done(*calls, text="", why="stop"):
    return [{"message": {"role": "assistant", "content": text, "tool_calls": list(calls)}, "done": False},
            {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": why,
             "prompt_eval_count": 90, "eval_count": 10}]


FINISH = done(use("finish", status="done", message="It shows 15."))


@pytest.fixture
def ollama(monkeypatch):
    class Server:
        turns, requests, status, delay, memory = [], [], 200, 0, []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            Server.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            time.sleep(Server.delay)
            self.send_response(Server.status)
            self.end_headers()
            parts = [{"error": "no such thing"}] if Server.status != 200 else Server.turns.pop(0)
            for part in parts:
                self.wfile.write(json.dumps(part).encode() + b"\n")

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"models": [{"name": n} for n in Server.memory]}).encode())

        def log_message(self, *_):
            pass

    Server.turns, Server.requests = [], []
    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setattr(local, "PORT", web.server_port)
    yield Server
    web.shutdown()
    web.server_close()


def agent(ollama, *turns, pressed=None):
    ollama.turns[:] = turns
    control = RunControl()
    tools = {t["name"]: (t, lambda **given: pressed.append(given) or "Display is 15") for t in BACKGROUND_TOOLS}
    one = Agent(FakeDriver(control), control, "", lambda _q: "yes", model=local.MODEL)
    one.use(tools, in_background=True)
    return one


def test_a_whole_task(ollama):
    pressed = []
    one = agent(ollama, done(use("press", controls=[1, 2])), FINISH, pressed=pressed)
    one.left = lambda: 0  # a used-up Claude budget does not matter
    outcome = one.run("Add 7 and 8")
    assert (outcome.status, outcome.message, outcome.steps, outcome.cost) == ("done", "It shows 15.", 2, 0)
    assert pressed == [{"controls": [1, 2]}]
    last = ollama.requests[-1]["messages"]
    assert [m["role"] for m in last] == ["system", "user", "assistant", "tool"]
    assert last[-1] == {"role": "tool", "tool_name": "press", "content": "Display is 15"}
    assert last[2]["tool_calls"] == [use("press", controls=[1, 2])]


def test_the_screen_is_never_offered(ollama):
    one = agent(ollama, FINISH, pressed=[])
    one.run("Hello")
    names = {tool["function"]["name"] for tool in ollama.requests[0]["tools"]}
    assert {"press", "fill", "finish", "ask_user"} <= names
    assert not names & {"use_mouse", "picture_of_window", "computer", "screenshot"}
    assert "use_mouse" not in ollama.requests[0]["messages"][0]["content"]


def test_mistakes_are_sent_back_not_carried_out(ollama):
    pressed = []
    one = agent(ollama, done(use("press", controls="all")), done(use("press")), done(use("fly")),
                done(use("finish", status="great", message="x")), FINISH, pressed=pressed)
    assert one.run("Go").status == "done"
    assert pressed == []
    errors = [m["content"] for m in ollama.requests[-1]["messages"] if m["role"] == "tool"]
    assert "must be a list" in errors[0] and "missing: controls" in errors[1]
    assert "no such tool" in errors[2] and "one of: done, blocked" in errors[3]


def test_an_answer_without_finish_is_not_called_a_failure(ollama):
    one = agent(ollama, done(text="It shows 15."), done(text="It is 15."), pressed=[])
    outcome = one.run("Go")
    assert (outcome.status, outcome.message) == ("answered", "It is 15.")


def test_a_cut_off_answer_does_nothing(ollama):
    pressed = []
    one = agent(ollama, done(use("press", controls=[1]), why="length"), pressed=pressed)
    assert one.run("Go").status == "blocked" and pressed == []


def test_half_an_answer_does_nothing(ollama):
    pressed = []
    one = agent(ollama, done(use("press", controls=[1]))[:1], pressed=pressed)
    with pytest.raises(AgentError, match="stopped answering"):
        one.run("Go")
    assert pressed == []


def test_stop_while_it_is_thinking(ollama):
    ollama.delay = 3
    one = agent(ollama, FINISH, pressed=[])
    threading.Timer(0.3, one.control.stop).start()
    start = time.monotonic()
    assert one.run("Go").status == "stopped"
    assert time.monotonic() - start < 1.5


@pytest.mark.parametrize("status, words", [(404, "ollama pull"), (500, "no such thing")])
def test_problems_in_plain_words(ollama, status, words):
    ollama.status = status
    with pytest.raises(AgentError, match=words):
        agent(ollama, pressed=[]).run("Go")


def test_loading_is_announced(ollama):
    said = []
    for memory in ([], [local.MODEL]):
        ollama.memory = memory
        one = agent(ollama, FINISH, pressed=[])
        one.notice = said.append
        one.run("Go")
    assert len(said) == 1 and "Loading" in said[0]


def test_ollama_is_not_running(ollama, monkeypatch):
    def refuse():
        class Closed:
            sock = None

            def request(self, *_):
                raise ConnectionRefusedError

            def close(self):
                pass
        return Closed()

    monkeypatch.setattr(local.think, "__defaults__", (lambda: False, refuse))
    with pytest.raises(AgentError, match="Open Ollama"):
        agent(ollama, pressed=[]).run("Go")


@pytest.mark.parametrize("tool, given, wanted", [
    ("press", {"controls": ["3", 4.0]}, {"controls": [3, 4]}),
    ("press", {"controls": "[3, 4]"}, {"controls": [3, 4]}),
    ("fill", {"control": "3", "text": 12}, {"control": 3, "text": "12"}),
    ("write_excel", {"path": "a.xlsx", "sheet": "", "cells": [{"cell": "A1", "value": 5, "bold": "True"}]},
     {"path": "a.xlsx", "sheet": "", "cells": [{"cell": "A1", "value": "5", "bold": True}]}),
])
def test_near_misses_are_understood(tool, given, wanted):
    assert local.fit(given, TOOLS[tool]) == wanted


@pytest.mark.parametrize("tool, given", [
    ("press", {"controls": [1.5]}), ("press", {"controls": [True]}), ("press", {"controls": [1], "force": True}),
    ("fill", {"control": 1, "text": None}), ("move_files", {"moves": [{"from": "a"}]}), ("press", [1]),
])
def test_wrong_shapes_are_refused(tool, given):
    with pytest.raises(ValueError):
        local.fit(given, TOOLS[tool])


def tool_results(*texts):
    return [{"role": "system", "content": "s"}, {"role": "user", "content": "the command"},
            *({"role": "tool", "tool_name": "press", "content": t} for t in texts)]


def test_old_results_are_shortened_first():
    squeezed = local.squeeze(tool_results("a" * 30000, "b" * 9000, "c" * 9000), [])
    assert squeezed[1]["content"] == "the command"
    assert len(squeezed[2]["content"]) < 400 and squeezed[4]["content"] == "c" * 9000


def test_too_long_is_said_not_hidden():
    with pytest.raises(local.LocalError, match="too long"):
        local.squeeze(tool_results("a" * 90000), [])


def test_the_free_ai_does_not_load_claudes_library():
    import subprocess
    import sys

    code = ("import sys; from screentutor import agent, local, quiet; "
            "agent.Agent(None, None, '', None, model=local.MODEL)._desktop(); print('anthropic' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "False"

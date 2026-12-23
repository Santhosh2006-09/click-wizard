import json

import anthropic
import httpx2
import pytest
from PIL import Image

from screentutor.tutor import AITutor, TutorError


def tutor_replying(reply, stop_reason="end_turn", status=200, seen=None):
    """A tutor using the real SDK, with the network replaced."""

    def handle(request):
        if seen is not None:
            seen.update(json.loads(request.content))
        if status != 200:
            body = {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}
            return httpx2.Response(status, json=body)
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "test",
            "content": [{"type": "text", "text": text}], "stop_reason": stop_reason,
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
        })

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle))
    return AITutor(anthropic.Anthropic(api_key="test", http_client=http, max_retries=0))


STEP = {"status": "step", "instruction": "Click Insert.", "box": {"x1": 10, "y1": 20, "x2": 110, "y2": 60}}


def test_step_is_mapped_to_real_screen_pixels():
    seen = {}
    screen = Image.new("RGB", (3840, 2160))
    step = tutor_replying(STEP, seen=seen).next_step("Make a chart", ["Open Excel."], screen)
    assert step.instruction == "Click Insert."
    assert step.box[0] > 10 and step.box[2] > 110
    assert seen["output_config"]["effort"] == "low"
    assert seen["output_config"]["format"]["type"] == "json_schema"
    prompt = seen["messages"][0]["content"][1]["text"]
    assert "Make a chart" in prompt and "1. Open Excel." in prompt


def test_done_has_no_highlight():
    step = tutor_replying({**STEP, "status": "done"}).next_step("x", [], Image.new("RGB", (800, 600)))
    assert (step.status, step.box) == ("done", None)


@pytest.mark.parametrize("options, message", [
    ({"reply": STEP, "status": 401}, "API key"),
    ({"reply": STEP, "stop_reason": "refusal"}, "declined"),
    ({"reply": '{"status": "st', "stop_reason": "max_tokens"}, "incomplete"),
])
def test_failures_become_plain_messages(options, message):
    with pytest.raises(TutorError, match=message):
        tutor_replying(**options).next_step("x", [], Image.new("RGB", (800, 600)))


def test_missing_key_is_explained(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "ANTHROPIC_CONFIG_DIR"):
        monkeypatch.setenv(name, str(tmp_path))
    with pytest.raises(TutorError, match="No API key"):
        AITutor().next_step("x", [], Image.new("RGB", (800, 600)))

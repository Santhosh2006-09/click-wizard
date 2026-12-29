"""The real SDK talking to a scripted AI, so no key, network or money is needed."""

import json

import anthropic
import httpx2


def act(name, **values):
    return {"type": "tool_use", "name": name, "input": values, "toolset_name": "computer"}


def call(name, /, **values):
    return {"type": "tool_use", "name": name, "input": values}


def finish(status="done", message="All done."):
    return call("finish", status=status, message=message)


def scripted_client(turns, requests, usage=None, before=None):
    """Each turn is a list of blocks, or (blocks, stop_reason), or a function returning either."""
    usage = usage or {"input_tokens": 100, "output_tokens": 50,
                      "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000}
    turns = iter(turns)

    def handle(request):
        requests.append(json.loads(request.content))
        if before:
            before(len(requests))
        turn = next(turns)
        turn = turn() if callable(turn) else turn
        if isinstance(turn, (int, str)):  # an error, by number or by message
            status, words = (turn, "no") if isinstance(turn, int) else (400, turn)
            return httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": words}})
        blocks, stop = turn if isinstance(turn, tuple) else (turn, None)
        stop = stop or ("tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn")
        events = [{"type": "message_start", "message": {
            "id": "msg", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {**usage, "output_tokens": 1}}}]
        for i, block in enumerate(blocks):
            if block["type"] == "text":
                start, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": block["text"]}
            else:
                start = {**block, "id": f"toolu_{len(requests)}_{i}", "input": {}}
                delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            events += [{"type": "content_block_start", "index": i, "content_block": start},
                       {"type": "content_block_delta", "index": i, "delta": delta},
                       {"type": "content_block_stop", "index": i}]
        events += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                    "usage": usage}, {"type": "message_stop"}]
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle))
    return anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)

"""Talks to a free AI model running on this PC through Ollama. Nothing is sent over the internet."""

import http.client
import json
import queue
import threading
import uuid
from dataclasses import dataclass, field

MODEL = "qwen3.5:9b"
HOST, PORT = "127.0.0.1", 11434
CONTEXT = 16384  # tokens it can hold at once; more would not fit on a common graphics card
ROOM = 2048  # tokens kept free for the answer
LETTERS_PER_TOKEN = 3  # a low guess, so the estimate errs on the safe side
KEEP_RESULTS = 2  # the newest tool results are never shortened
SHORT = 200
WAIT_SECONDS = 180
KEEP_LOADED = "2m"  # after use; it holds about 6 GB of graphics memory, and loading it again is slow
NOT_RUNNING = "The free AI is not running. Open Ollama, then try again."
NOT_DOWNLOADED = f"The free AI is not downloaded yet. Run this in a terminal: ollama pull {MODEL}"
TOO_LONG = "This is too long for the free AI. Press New task, or choose Claude in Settings."


class LocalError(Exception):
    """A problem worth showing to the user in plain words."""


@dataclass
class Text:
    text: str
    type: str = "text"


@dataclass
class Call:
    name: str
    input: dict
    problem: str = ""  # why it cannot be carried out
    type: str = "tool_use"
    toolset_name: str | None = None
    id: str = field(default_factory=lambda: f"call_{uuid.uuid4().hex}")


@dataclass
class Reply:
    content: list
    stop_reason: str
    tokens: int


def fit(value, schema, name="input"):
    """The value in the shape the schema asks for. Small models often send "3" for 3. Raises ValueError."""
    kind = schema["type"]
    if kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{name} must be an object.")
        wanted = schema["properties"]
        if missing := [key for key in schema["required"] if key not in value]:
            raise ValueError(f"{name} is missing: {', '.join(missing)}.")
        if unknown := [str(key) for key in value if key not in wanted]:
            raise ValueError(f"{name} has unknown values: {', '.join(unknown)}.")
        return {key: fit(item, wanted[key], key) for key, item in value.items()}
    if kind in ("array", "integer", "boolean") and isinstance(value, str):
        try:
            value = json.loads(value.lower() if kind == "boolean" else value)
        except ValueError:
            pass
    if kind == "array":
        if not isinstance(value, list):
            raise ValueError(f"{name} must be a list.")
        return [fit(item, schema["items"], f"an item of {name}") for item in value]
    if kind == "integer":
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{name} must be a whole number.")
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be true or false.")
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    elif not isinstance(value, str):
        raise ValueError(f"{name} must be text.")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{name} must be one of: {', '.join(schema['enum'])}.")
    return value


def _plain(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part["text"] if part["type"] == "text" else "(a picture)" for part in content)


def translate(system, messages) -> list[dict]:
    """The conversation the way Ollama wants it."""
    out, names = [{"role": "system", "content": system}], {}
    for message in messages:
        if message["role"] == "assistant":
            calls = [block for block in message["content"] if block.type == "tool_use"]
            names |= {call.id: call.name for call in calls}
            entry = {"role": "assistant",
                     "content": "".join(b.text for b in message["content"] if b.type == "text")}
            if calls:
                entry["tool_calls"] = [{"function": {"name": c.name, "arguments": c.input}} for c in calls]
            out.append(entry)
            continue
        for block in message["content"]:
            if block["type"] == "tool_result":
                text = _plain(block["content"])
                out.append({"role": "tool", "tool_name": names.get(block["tool_use_id"], ""),
                            "content": f"Error: {text}" if block.get("is_error") else text})
            else:
                out.append({"role": "user", "content": block["text"]})
    return out


def squeeze(messages, tools) -> list[dict]:
    """Shorten old tool results until everything fits. Ollama would silently drop the oldest messages instead."""
    def size():
        return len(json.dumps([messages, tools], ensure_ascii=False)) / LETTERS_PER_TOKEN

    old = [m for m in messages if m["role"] == "tool"][:-KEEP_RESULTS]
    for message in old:
        if size() <= CONTEXT - ROOM:
            break
        if len(message["content"]) > SHORT:
            message["content"] = message["content"][:SHORT] + "\n(The rest was removed to save space. Look again if needed.)"
    if size() > CONTEXT - ROOM:
        raise LocalError(TOO_LONG)
    return messages


def _connect():
    return http.client.HTTPConnection(HOST, PORT, timeout=WAIT_SECONDS)


def loaded() -> bool:
    """Whether the model is in memory. Loading it from the disk is the slowest part."""
    connection = http.client.HTTPConnection(HOST, PORT, timeout=2)
    try:
        connection.request("GET", "/api/ps")
        return any(m["name"] == MODEL for m in json.loads(connection.getresponse().read())["models"])
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        return True  # the next request will say what is wrong
    finally:
        connection.close()


def downloaded() -> bool:
    """Whether this PC already has Ollama running with the model in it."""
    connection = http.client.HTTPConnection(HOST, PORT, timeout=3)
    try:
        connection.request("GET", "/api/tags")
        return any(m["name"] == MODEL for m in json.loads(connection.getresponse().read())["models"])
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        return False
    finally:
        connection.close()


def _stream(connection, body, out):
    """Runs on its own thread, so Stop works while the model is still reading."""
    try:
        connection.request("POST", "/api/chat", json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raw = response.read().decode("utf-8", "replace")
            try:
                reason = json.loads(raw)["error"]
            except (ValueError, KeyError, TypeError):
                reason = raw
            out.put(LocalError(NOT_DOWNLOADED if response.status == 404
                               else f"The free AI returned an error: {str(reason)[:200]}"))
            return
        for line in response:
            if line.strip():
                out.put(json.loads(line))
        out.put(None)
    except ConnectionRefusedError:
        out.put(LocalError(NOT_RUNNING))
    except TimeoutError:
        out.put(LocalError("The free AI took too long to answer. Try again, or try a shorter task."))
    except Exception:  # the connection also ends here when the user presses Stop
        out.put(LocalError("The free AI stopped answering. Try again."))
    finally:
        connection.close()


def think(system, tools, messages, stopped=lambda: False, connect=_connect) -> Reply | None:
    """One answer from the model, or None if the user stopped it."""
    offered = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                 "parameters": t["input_schema"]}} for t in tools]
    body = {"model": MODEL, "messages": squeeze(translate(system, messages), offered), "tools": offered,
            "stream": True, "think": False, "keep_alive": KEEP_LOADED,
            "options": {"num_ctx": CONTEXT, "num_predict": ROOM, "temperature": 0.2}}
    connection, parts = connect(), queue.Queue()
    threading.Thread(target=_stream, args=(connection, body, parts), daemon=True).start()
    text, calls, last = "", [], {}
    while True:
        if stopped():
            if connection.sock:
                try:
                    connection.sock.shutdown(2)  # Ollama stops working when the connection ends
                except OSError:
                    pass
            return None
        try:
            part = parts.get(timeout=0.05)
        except queue.Empty:
            continue
        if isinstance(part, LocalError):
            raise part
        if part is None:
            break
        if "error" in part:
            raise LocalError(f"The free AI returned an error: {str(part['error'])[:200]}")
        message = part.get("message") or {}
        text += message.get("content") or ""
        calls += message.get("tool_calls") or []
        last = part
    if not last.get("done"):
        raise LocalError("The free AI stopped answering. Try again.")
    schemas = {t["name"]: t["input_schema"] for t in tools}
    content = [Text(text)] if text.strip() else []
    for raw in calls:
        function = raw["function"]
        name, given, problem = function["name"], function.get("arguments") or {}, ""
        try:
            if name in schemas:
                given = fit(given, schemas[name])
        except ValueError as error:
            problem = f"Not executed. {error}"
        content.append(Call(name, given if isinstance(given, dict) else {}, problem))
    stop = "max_tokens" if last.get("done_reason") == "length" else "tool_use" if calls else "end_turn"
    return Reply(content, stop, (last.get("prompt_eval_count") or 0) + (last.get("eval_count") or 0))

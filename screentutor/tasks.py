"""Saved tasks with blanks, tasks for later, and guides written from what was done."""

import re
from datetime import datetime, timedelta

BLANK = re.compile(r"\{([^{}\n]{1,40})\}")


def blanks(command) -> list[str]:
    """Names of the {blanks} in a saved task, in order, once each."""
    return list(dict.fromkeys(name.strip() for name in BLANK.findall(command)))


def fill(command, values) -> str:
    return BLANK.sub(lambda m: values[m[1].strip()], command)


def when(text, now=None) -> datetime:
    """Understands "20" (minutes from now), "18:30" and "6:30 pm"."""
    now = now or datetime.now()
    text = text.strip().lower().replace(".", "")
    if text.isdigit() and 1 <= int(text) <= 1440:
        return now + timedelta(minutes=int(text))
    for pattern in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            clock = datetime.strptime(text, pattern)
        except ValueError:
            continue
        due = now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
        return due if due > now else due + timedelta(days=1)
    raise ValueError("Type minutes from now, such as 20, or a time, such as 18:30.")


VERBS = {"click": "Click", "double_click": "Double-click", "right_click": "Right-click", "drag": "Drag",
         "scroll": "Scroll in"}


def instruction(action, target) -> str:
    """The action as a step that a person could follow."""
    name = " ".join(target.name.split())[:60]
    if action.kind == "type":
        text = action.text if len(action.text) <= 300 else action.text[:300] + "..."
        return f"Type `{text.replace('`', chr(39))}`" + (f" in **{name}**" if name else "")
    if action.kind == "key":
        return "Press **" + "+".join(k.capitalize() for k in action.text.split("+")) + "**"
    if action.kind == "move":
        return ""
    return f"{VERBS[action.kind]} " + (f"**{name}**" if name else "the control shown")


def guide(command, steps, result) -> str:
    """A Markdown guide. `steps` holds (app, instruction) pairs in order."""
    lines, app, number, last, repeats = [f"# {' '.join(command.split())}", ""], None, 0, None, 1
    for place, text in steps:
        if not text:
            continue
        if place != app:
            app, last = place, None
            lines += ["", f"## In {place}", ""] if number else [f"## In {place}", ""]
        if text == last:
            repeats += 1
            lines[-1] = f"{number}. {text} ({repeats} times)"
            continue
        number, last, repeats = number + 1, text, 1
        lines.append(f"{number}. {text}")
    if not number:
        lines.append("No clicks or typing were needed.")
    return "\n".join([*lines, "", f"**Result:** {result}", ""])

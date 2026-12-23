from datetime import datetime

import pytest

from screentutor.policy import Action, Target
from screentutor.tasks import blanks, fill, guide, instruction, when

NOW = datetime(2026, 12, 24, 17, 0)


def test_blanks():
    command = "Email {who} about {topic}, then thank {who}"
    assert blanks(command) == ["who", "topic"]
    assert fill(command, {"who": "Sam {x}", "topic": r"\1"}) == r"Email Sam {x} about \1, then thank Sam {x}"


@pytest.mark.parametrize("text, day, hour, minute", [
    ("20", 24, 17, 20), ("18:30", 24, 18, 30), ("6:30 pm", 24, 18, 30), ("6 PM", 24, 18, 0), ("09:15", 25, 9, 15)])
def test_times(text, day, hour, minute):
    due = when(text, NOW)
    assert (due.day, due.hour, due.minute) == (day, hour, minute)


@pytest.mark.parametrize("text", ["", "soon", "25:00", "0", "99999", "-5"])
def test_unclear_times(text):
    with pytest.raises(ValueError):
        when(text, NOW)


def test_guide():
    target = Target(app="excel.exe", name="Insert", kind="button")
    steps = [("Excel", instruction(Action("click"), target)), ("Excel", instruction(Action("move"), target)),
             ("Excel", instruction(Action("key", "tab"), target)), ("Excel", instruction(Action("key", "tab"), target)),
             ("Notepad", instruction(Action("type", "a`b"), Target(name="Text")))]
    text = guide("Make a table", steps, "Made it.")
    assert "## In Excel\n\n1. Click **Insert**\n2. Press **Tab** (2 times)" in text
    assert "## In Notepad\n\n3. Type `a'b` in **Text**" in text and text.endswith("**Result:** Made it.\n")

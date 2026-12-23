"""Speaks into a sound file and listens to it, so no microphone or speaker is used."""

import sys

import pytest

from screentutor import voice

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def test_what_is_said_is_heard(tmp_path):
    speaker, sound = voice.Speaker(), tmp_path / "said.wav"
    speaker.say("Open the calculator and add seven and eight", sound)
    speaker.process.wait(30)
    heard = voice.listen(sound).lower()
    assert "calculator" in heard and "seven" in heard


def test_odd_text_is_only_ever_spoken(tmp_path):
    mark = tmp_path / "mark"
    speaker = voice.Speaker()
    speaker.say(f"'; New-Item '{mark}'; $(New-Item '{mark}') \u00e9", tmp_path / "said.wav")
    assert speaker.process.wait(30) == 0 and not mark.exists()

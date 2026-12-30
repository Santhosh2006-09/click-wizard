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


def wake(tmp_path, *said):
    """What the app is told when these are said, with pauses between them."""
    import time

    sound, events = tmp_path / "said.wav", []
    marks = "".join(f'$b.AppendText("{t}"); $b.AppendBreak([TimeSpan]::FromSeconds(2));' for t in said)
    voice._run("Add-Type -AssemblyName System.Speech; $v = [System.Speech.Synthesis.SpeechSynthesizer]::new();"
               "$v.SetOutputToWaveFile($env:SCREEN_TUTOR_WAV); $b = [System.Speech.Synthesis.PromptBuilder]::new();"
               f"$b.AppendBreak([TimeSpan]::FromSeconds(1)); {marks} $v.Speak($b); $v.Dispose()", sound).wait(30)
    waker = voice.Waker(lambda *event: events.append(event), sound)
    waker.start()
    end = time.monotonic() + 30
    while time.monotonic() < end and not (events and events[-1][0] == "deaf"):  # the sound ran out
        time.sleep(0.1)
    waker.close()
    return events[:-1]


def test_its_name_wakes_it_and_the_next_words_are_the_command(tmp_path):
    events = wake(tmp_path, "Screen Tutor", "open the calculator and add seven and eight")
    assert events[0] == ("woke", True) and events[1][0] == "spoken" and "calculator" in events[1][1].lower()


def test_name_and_command_in_one_breath(tmp_path):
    events = wake(tmp_path, "Click Wizard, open calculator and add seven and eight")
    assert events[0] == ("woke", False) and "calculator" in events[1][1].lower()


def test_ordinary_talk_does_not_wake_it(tmp_path):
    assert wake(tmp_path, "My tutor said the screen was too bright", "Click the next button and wait",
                "We watched a film about a wizard and his friends") == []


def test_switching_off_stops_the_helper():
    waker = voice.Waker(lambda *event: None)
    waker.process = process = voice._run("Start-Sleep 60")
    waker.close()
    assert process.wait(5) is not None and not waker.on

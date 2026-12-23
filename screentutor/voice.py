"""Speech in and out with the engines built into Windows. No sound leaves the PC."""

import base64
import os
import subprocess

LISTEN = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$all = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
if ($all.Count -eq 0) { exit 3 }
$ear = [System.Speech.Recognition.SpeechRecognitionEngine]::new($all[0])
$ear.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
try {
    if ($env:SCREEN_TUTOR_WAV) { $ear.SetInputToWaveFile($env:SCREEN_TUTOR_WAV) } else { $ear.SetInputToDefaultAudioDevice() }
} catch { exit 4 }
$ear.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.2)
$heard = $ear.Recognize([TimeSpan]::FromSeconds(10))
if ($heard) { $heard.Text }
"""
SPEAK = """
Add-Type -AssemblyName System.Speech
$voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
if ($env:SCREEN_TUTOR_WAV) { $voice.SetOutputToWaveFile($env:SCREEN_TUTOR_WAV) }
$voice.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:SCREEN_TUTOR_TEXT)))
$voice.Dispose()
"""
PROBLEMS = {3: "Windows has no speech recognition installed. Add it in Settings, under Speech.",
            4: "No microphone was found, or Windows is not letting apps use it."}


class VoiceError(Exception):
    pass


def _run(script, wav=None, **extra):
    environment = {**os.environ, **extra}
    environment.pop("SCREEN_TUTOR_WAV", None)
    if wav:
        environment["SCREEN_TUTOR_WAV"] = str(wav)
    code = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", code],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env=environment, creationflags=subprocess.CREATE_NO_WINDOW)


def listen(wav=None) -> str:
    """One spoken sentence as text, or empty if nothing was heard."""
    process = _run(LISTEN, wav)
    try:
        out, _ = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        raise VoiceError("Speech recognition did not answer.") from None
    if process.returncode:
        raise VoiceError(PROBLEMS.get(process.returncode, "Speech recognition did not start."))
    return out.decode("utf-8", "replace").strip()


class Speaker:
    """Reads one thing at a time; a new one cuts off the last."""

    def __init__(self):
        self.process = None

    def say(self, text, wav=None):
        self.hush()
        encoded = base64.b64encode(text[:1500].encode("utf-8")).decode("ascii")
        self.process = _run(SPEAK, wav, SCREEN_TUTOR_TEXT=encoded)

    def hush(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
        self.process = None

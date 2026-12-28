"""Speech in and out with the engines built into Windows. No sound leaves the PC."""

import base64
import os
import queue
import subprocess
import threading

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
# Stays ready, since starting it takes longer than turning a sentence into text.
HEAR = """
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$all = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
if ($all.Count -eq 0) { exit 3 }
$ear = [System.Speech.Recognition.SpeechRecognitionEngine]::new($all[0])
$ear.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
[Console]::Out.WriteLine('ready')
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $words = @()
    try {
        $ear.SetInputToWaveFile([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line)))
        while ($true) { $heard = $ear.Recognize(); if ($heard) { $words += $heard.Text } else { break } }
    } catch { }  # it complains at the end of the sound
    $ear.SetInputToNull()
    [Console]::Out.WriteLine('=' + ($words -join ' '))
}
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


def _run(script, wav=None, stdin=subprocess.DEVNULL, **extra):
    environment = {**os.environ, **extra}
    environment.pop("SCREEN_TUTOR_WAV", None)
    if wav:
        environment["SCREEN_TUTOR_WAV"] = str(wav)
    code = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", code],
                            stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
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


class Ear:
    """Turns recordings into text with a helper that stays loaded."""

    def __init__(self):
        self.process, self.lines = None, None
        self.lock = threading.Lock()

    def warm_up(self):
        with self.lock:
            try:
                self._ready()
            except (VoiceError, OSError):
                pass  # hear tries again and reports it

    def _ready(self):
        if self.process and self.process.poll() is None:
            return
        self.process = _run(HEAR, stdin=subprocess.PIPE)
        self.lines = queue.Queue()

        def read(out, lines):
            for line in out:
                lines.put(line.decode("utf-8", "replace").strip())
            lines.put(None)

        threading.Thread(target=read, args=(self.process.stdout, self.lines), daemon=True).start()
        if self._next(20) != "ready":
            raise VoiceError(PROBLEMS.get(self.process.wait(5), "Speech recognition did not start."))

    def _next(self, seconds):
        try:
            return self.lines.get(timeout=seconds)
        except queue.Empty:
            self.close()
            raise VoiceError("Speech recognition did not answer.") from None

    def hear(self, path) -> str:
        with self.lock:
            self._ready()
            self.process.stdin.write(base64.b64encode(str(path).encode("utf-8")) + b"\n")
            self.process.stdin.flush()
            line = self._next(30)
            if line is None:
                raise VoiceError("Speech recognition stopped. Try again.")
            return line.removeprefix("=").strip()

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
        self.process = None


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

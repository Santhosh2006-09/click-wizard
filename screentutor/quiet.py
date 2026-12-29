"""Runs Screen Tutor out of sight: an icon, hold-to-talk, and a small message when it matters."""

import os
import queue
import threading
import time

from . import doer, voice, windows
from .popup import Popup
from .tray import TALK_KEYS, Tray

SAME_TALK_SECONDS = 300  # after this long, a command starts a new conversation
YES, NO = {"yes", "yeah", "allow", "allow it", "ok", "okay"}, {"no", "nope", "don't", "do not", "don't allow"}
HELLO = f"Screen Tutor is running out of sight. Hold {TALK_KEYS}, say what you want done, then let go."


class Quiet:
    def __init__(self, root, page, tutor_app, tray=None, ear=None, popup=None):
        self.root, self.page = root, page
        self.events = queue.SimpleQueue()
        self.popup = popup or Popup(root)
        self.ear = ear or voice.Ear()
        self.tray = tray or Tray(lambda *event: self.events.put(event))
        self.hearing = False  # keys held, or speech being turned into text
        self.paused = False
        self.last_end = 0.0
        self.again = None  # shows the open question again after a message covered it
        page.on_event = self.on_event
        page.extra_handles = [self.popup.handle]
        page.choice.set(doer.BACK)
        page.new_task()
        page.show_page()
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        tutor_app.other_shortcut = self.open
        self.tray.start()
        threading.Thread(target=self.ear.warm_up, daemon=True).start()
        self.popup.notice(HELLO, 8)
        self.poll()

    # What the user does

    def poll(self):
        while not self.events.empty():
            kind, *values = self.events.get()
            getattr(self, "on_" + kind)(*values)
        paused = bool(self.page.control and self.page.control.paused and not self.page.asking)
        if paused and not self.paused:
            self._ask("You moved the mouse or pressed a key, so it paused.",
                      lambda yes: self.page.resume() if yes else self.page.stop(), "Continue", "Stop")
        elif self.paused and not paused and not self.page.asking:
            self._answered()
        self.paused = paused
        state = ("listening" if self.hearing else "asking" if self.page.asking or paused
                 else "working" if self.page.running else "ready")
        self.tray.set(state, {"listening": "Listening", "asking": "It has a question for you", "working":
                              "Working. Ctrl+Alt+Q stops it"}.get(state, f"Screen Tutor. Hold {TALK_KEYS} to talk"))
        self.timer = self.root.after(40, self.poll)

    def on_listening(self):
        self.hearing = True
        self.page.speaker.hush()
        self.popup.notice("Listening. Let go when you have finished.", 60, recording=True)

    def on_problem(self, text):
        self.hearing = False
        self._say(text)

    def on_recorded(self, path):
        def work():
            try:
                self.events.put(("heard", self.ear.hear(path), ""))
            except (voice.VoiceError, OSError) as error:
                self.events.put(("heard", "", str(error)))
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass

        threading.Thread(target=work, daemon=True).start()

    def on_heard(self, text, problem):
        self.hearing = False
        if text:
            self.command(text)
        else:
            self._say(problem or "Nothing was heard. Try again a little closer to the microphone.")

    def on_menu(self, name):
        {"Open window": self.open, "New task": self.new_task, "Undo file changes": self.undo,
         "Stop": self.page.stop, "Quit": self.quit}[name]()

    def command(self, text):
        """Words from the user: a new command, a follow-up, a correction or an answer."""
        page, plain = self.page, text.lower().strip(" .!")
        if page.asking in ("approve", "later") and plain in NO:
            page.answer(False)
        elif page.asking in ("approve", "later") and plain in YES:
            self._say("To be safe, press the button to allow it.")  # speech is misheard too easily
        elif page.running:
            self._say(f'Heard: "{text}"', 2.5)
            page.send(text)
        elif not page.free and not page.settings.background_ok:
            self._ask(doer.CONSENT_BACKGROUND, lambda yes: self._agree(text) if yes else None, "I agree", "Not now")
        else:
            self._begin(text)

    def _agree(self, text):
        self.page.settings.background_ok = True
        self.page._save_settings("")
        self._begin(text)

    def _begin(self, text):
        if self.page.asking == "later":
            self.page.answer(False)
        if self.page.agent and time.monotonic() - self.last_end > SAME_TALK_SECONDS:
            self._fresh()
        self.page.show_page()
        self.popup.notice(f'Heard: "{text}"', 2.5)
        self.page.start(text)

    def _fresh(self):
        changes = self.page.files.changes  # Undo should outlast the conversation
        self.page.new_task()
        self.page.files.changes = changes

    def new_task(self):
        if self.page.running:
            self._say("Stop the current task first.")
            return
        self._fresh()
        self.popup.notice("Ready for a new task.")

    def undo(self):
        self._say("Stop the current task first." if self.page.running else self.page.files.undo())

    def open(self):
        self.popup.hide() if not self.page.asking else None
        self.root.deiconify()
        self.root.lift()
        self.page.shortcut()

    def quit(self):
        self.root.after_cancel(self.timer)
        self.tray.close()
        self.page.close()
        self.ear.close()
        self.root.after(150, self.root.destroy)

    # What the task does

    def _say(self, text, seconds=None):
        """Show a message, then return to the question that was open."""
        again = self.again
        self.popup.notice(text, seconds)
        if again:
            self.root.after(int(1000 * (seconds or 3)), lambda: again() if self.again is again else None)

    def _ask(self, text, respond, yes, no):
        def answered(value):
            self.again = None
            respond(value)

        self.again = lambda: self.popup.ask(text, answered, yes, no)
        self.again()

    def _answered(self):
        self.again = None
        if self.popup.respond:
            self.popup.hide()

    def on_event(self, kind, *values):
        if kind == "approve":
            self._ask(values[0], self.page.answer, values[1], "Don't allow")
        elif kind == "later":
            self._ask(values[0], self.page.answer, "Start it", "Not now")
        elif kind == "ask":
            self.again = lambda: self.popup.question(values[0], self.page.send)
            self.again()
        elif kind == "answered":
            self._answered()
        elif kind == "end":
            self._answered()
            self.last_end = time.monotonic()
            if self.root.state() != "normal":
                self.popup.notice(values[0])

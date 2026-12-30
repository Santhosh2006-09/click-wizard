"""Runs Click Wizard out of sight: an icon, hold-to-talk, and a small message when it matters."""

import os
import queue
import threading
import time
import winsound

from . import NAME, doer, voice
from .popup import Popup
from .tray import LISTEN, TALK_KEYS, Tray

SAME_TALK_SECONDS = 300  # after this long, a command starts a new conversation
YES, NO = {"yes", "yeah", "allow", "allow it", "ok", "okay"}, {"no", "nope", "don't", "do not", "don't allow"}
STOP = {"stop", "stop it", "stop that", "cancel"}
EAR_SECONDS = 300  # how long the hold-to-talk helper stays loaded after use
LISTEN_AGAIN_SECONDS = 15  # after the microphone was lost
HELLO_LISTENING = f'{NAME} is ready. Say "{NAME}", wait for the beep, then say what you want done.'
HELLO = f"{NAME} is running out of sight. Hold {TALK_KEYS}, say what you want done, then let go."


class Quiet:
    def __init__(self, root, page, tutor_app, tray=None, ear=None, popup=None, waker=None):
        self.root, self.page = root, page
        self.events = queue.SimpleQueue()
        self.popup = popup or Popup(root)
        self.ear = ear or voice.Ear()
        self.tray = tray or Tray(lambda *event: self.events.put(event))
        self.waker = waker or voice.Waker(lambda *event: self.events.put(event))
        self.woken = False  # it heard its name and waits for the command
        self.lost = False  # it already said that it cannot listen
        self.hearing = False  # keys held, or speech being turned into text
        self.paused = False
        self.last_end = 0.0
        self.again_timer = self.ear_timer = None
        self.again = None  # shows the open question again after a message covered it
        page.on_event = self.on_event
        page.extra_handles = [self.popup.handle]
        page.choice.set(doer.BACK)
        page.new_task()
        page.show_page()
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        tutor_app.other_shortcut = self.open
        self.tray.start()
        self.listen()
        self.popup.notice(HELLO_LISTENING if page.settings.listen else HELLO, 8)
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
                              "Working. Ctrl+Alt+Q stops it"}.get(state, self._idle_tip()))
        self.timer = self.root.after(40, self.poll)

    def _idle_tip(self):
        return f"{NAME}. Say its name or hold {TALK_KEYS}" if self.waker.on else f"{NAME}. Hold {TALK_KEYS} to talk"

    def listen(self):
        """Match the microphone to the setting."""
        self.tray.listening = wanted = self.page.settings.listen
        self.waker.start() if wanted else self.waker.close()

    def switch_listening(self):
        settings = self.page.settings
        settings.listen = not settings.listen
        self.page._save_settings("")
        if self.woken and not settings.listen:
            self.woken = self.hearing = False
        self.listen()
        self._say(f'Listening for "{NAME}". The sound stays on this PC and is not saved.' if settings.listen
                  else "The microphone is off, except while you hold the keys.")

    def on_woke(self, waiting):
        if self.hearing:
            return  # the user is already holding the keys
        self.hearing = self.woken = True
        self.page.speaker.hush()
        if waiting:
            threading.Thread(target=winsound.Beep, args=(880, 130), daemon=True).start()
            self.popup.notice("Listening. Say what you want done.", 20, recording=True)

    def on_spoken(self, text):
        self.lost = False
        if self.woken:
            self.woken = False
            self.on_heard(text, "Nothing was heard after the beep. Say its name to try again.")

    def on_deaf(self, problem):
        if self.woken:
            self.woken = self.hearing = False
        if not self.lost:
            self._say(f"{problem} Until then, it cannot hear its name.")
        self.lost = True
        self.again_timer = self.root.after(1000 * LISTEN_AGAIN_SECONDS, self.listen)

    def on_listening(self):
        self.woken = False  # the keys win
        threading.Thread(target=self.ear.warm_up, daemon=True).start()  # loads while the user speaks
        self.hearing = True
        self.page.speaker.hush()
        self.popup.notice("Listening. Let go when you have finished.", 60, recording=True)

    def _rest_ear(self):
        """Free the helper's memory once the keys have not been used for a while."""
        if self.ear_timer:
            self.root.after_cancel(self.ear_timer)
        self.ear_timer = self.root.after(int(1000 * EAR_SECONDS), lambda: self._rest_ear() if self.hearing else self.ear.close())

    def on_problem(self, text):
        self.hearing = False
        self._rest_ear()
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
        self._rest_ear()
        if text:
            self.command(text)
        else:
            self._say(problem or "Nothing was heard. Try again a little closer to the microphone.")

    def on_menu(self, name):
        {"Open window": self.open, "New task": self.new_task, "Undo file changes": self.undo,
         "Stop": self.page.stop, LISTEN: self.switch_listening, "Quit": self.quit}[name]()

    def command(self, text):
        """Words from the user: a new command, a follow-up, a correction or an answer."""
        page, plain = self.page, text.lower().strip(" .!")
        if page.asking in ("approve", "later") and plain in NO:
            page.answer(False)
        elif page.asking in ("approve", "later") and plain in YES:
            self._say("To be safe, press the button to allow it.")  # speech is misheard too easily
        elif page.running and plain in STOP:
            page.stop()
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
        for timer in filter(None, (self.again_timer, self.ear_timer)):
            self.root.after_cancel(timer)
        self.waker.close()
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

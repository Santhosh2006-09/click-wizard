"""Stop, pause and continue for a running task."""

import threading
import time
from contextlib import contextmanager


class Stopped(Exception):
    """The task is over. Nothing more may be sent."""


class Paused(Exception):
    """The user took over. The current action was dropped."""


class RunControl:
    """Flags only, no locks, so the input watcher is never kept waiting."""

    QUIET_SECONDS = 0.7

    def __init__(self):
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._user_turns = 0
        self.shares_mouse = True  # false when nothing is clicked or typed, so the user need not wait
        self._last_user_input = 0.0
        self._settling = False  # Continue was pressed and the mouse may still drift
        self.stop_reason = ""

    @property
    def stopped(self):
        return self._stop.is_set()

    @property
    def paused(self):
        return self._pause.is_set()

    def stop(self, reason="You stopped it."):
        if not self.stopped:
            self.stop_reason = reason
            self._stop.set()

    def user_input(self):
        """Called for every real mouse or keyboard event."""
        quiet = self._quiet()
        self._last_user_input = time.monotonic()
        if not self.shares_mouse or self._user_turns or (self._settling and not quiet):
            return
        self._settling = False
        self._pause.set()

    def resume(self):
        """Continue. Nothing runs until the user's hands have been off for a moment."""
        self._last_user_input = time.monotonic()
        self._settling = True
        self._pause.clear()

    def _quiet(self):
        return time.monotonic() - self._last_user_input >= self.QUIET_SECONDS

    def check(self):
        if self.stopped:
            raise Stopped(self.stop_reason)
        if self.paused or (self._settling and not self._quiet()):
            raise Paused()

    def sleep(self, seconds):
        end = time.monotonic() + seconds
        while True:
            self.check()
            left = end - time.monotonic()
            if left <= 0:
                return
            self._stop.wait(min(left, 0.02))

    def wait_for_continue(self):
        """Block until Continue is pressed and the user's hands are off."""
        while self.paused or not self._quiet():
            if self._stop.wait(0.02):
                raise Stopped(self.stop_reason)
        self._settling = False

    @contextmanager
    def user_turn(self):
        """The user is meant to be clicking, so their input is not a takeover.

        Ends once input has been quiet for a moment, so a drifting mouse does
        not pause the task again straight away.
        """
        self._user_turns += 1
        try:
            yield
            while self.shares_mouse and not self.stopped and not self._quiet():
                self._stop.wait(0.02)
        finally:
            self._user_turns -= 1
        if self.stopped:
            raise Stopped(self.stop_reason)

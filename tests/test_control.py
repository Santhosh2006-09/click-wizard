import threading
import time

import pytest

from screentutor.control import Paused, RunControl, Stopped


def test_stop_ends_a_wait_quickly_and_wins_over_pause():
    control = RunControl()
    threading.Timer(0.1, control.stop, ["bye"]).start()
    began = time.monotonic()
    with pytest.raises(Stopped, match="bye"):
        control.sleep(5)
    assert time.monotonic() - began < 0.5
    control.user_input()
    with pytest.raises(Stopped):
        control.check()


def test_user_input_pauses_until_continue():
    control = RunControl()
    control.user_input()
    with pytest.raises(Paused):
        control.check()
    threading.Timer(0.1, control.resume).start()
    control.wait_for_continue()
    control.check()


def test_a_drifting_mouse_after_continue_does_not_pause_again():
    control = RunControl()
    control.user_input()

    def continue_then_drift():
        control.resume()
        for _ in range(5):
            time.sleep(0.05)
            control.user_input()

    threading.Thread(target=continue_then_drift).start()
    control.wait_for_continue()
    control.check()
    control.user_input()
    with pytest.raises(Paused):
        control.check()


def test_nothing_runs_while_the_mouse_still_moves_after_continue():
    control = RunControl()
    control.user_input()
    control.resume()
    control.user_input()  # the hand is still on the mouse
    assert not control.paused
    with pytest.raises(Paused):
        control.check()
    time.sleep(control.QUIET_SECONDS + 0.05)
    control.check()
    control.user_input()  # a new takeover
    assert control.paused


def test_stop_while_paused_or_asking():
    control = RunControl()
    control.user_input()
    threading.Timer(0.05, control.stop).start()
    with pytest.raises(Stopped):
        control.wait_for_continue()

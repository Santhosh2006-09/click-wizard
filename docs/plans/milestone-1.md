# Milestone 1: safe mouse and keyboard control

**Goal:** a scripted task runs in the practice sheet, and Stop, pause, app limits and blocked actions work. No AI. See [the PRD](../PRD.md).

**Pass when:** S1, S2, S3 and S5 pass against real windows.

## Pieces

| File | Provides |
|---|---|
| `policy.py` | `decide(action, target, allowed, own_pid) -> Verdict` (run, ask or refuse). No Windows code |
| `control.py` | `RunControl`: stop, pause, continue. `check()` raises `Stopped` or `Paused` |
| `watch.py` | `Watch`: the Ctrl+Alt+Q shortcut and real mouse and keyboard detection |
| `inspector.py` | `at_point(x, y)` and `at_focus()`, both returning a `Target` |
| `driver.py` | `Driver`: screenshot, click, drag, scroll, type, press, wait |
| `practice.py` | The sheet can run as its own process and report where its controls are |
| `autopilot.py` | Small status window and the scripted practice task |

## Decisions

1. The app's own input carries a private tag. Untagged input counts as the user, so remote control and macro tools also pause it.
2. Every input must be seen by the watcher. If one is not, the task stops, because pausing may no longer work.
3. A pause ends the current action and releases held buttons and keys. After Continue, the app looks again instead of finishing an old click.
4. Apps are allowed by process ID, chosen for each task. Screen Tutor's own process is always refused.
5. The target is read again after the pointer arrives and after any approval. A change means no click.
6. Anything the inspector cannot name needs approval. With no approval handler, the answer is no.

## Order

1. Policy, with table tests for every PRD row.
2. Control and watcher.
3. Inspector and driver, tested first with fakes, then on real windows (`pytest -m live`).
4. Practice task from start to finish.

## Cases that are easy to miss

- Focus moves to another window halfway through typing.
- Stop arrives during a drag, a wait or an approval.
- The user clicks "Allow" or "Continue" and the mouse drifts afterwards.
- The control under the pointer changes just before the click.
- The mouse buttons are swapped for a left-handed user.

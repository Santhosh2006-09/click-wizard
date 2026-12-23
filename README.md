# Screen Tutor

Ask how to do something in a Windows app, and Screen Tutor shows you where to click, one step at a time. You do every click yourself, so you learn the software instead of watching something else use it.

![Screen Tutor highlighting the PivotTable button in a practice spreadsheet](docs/demo.png)

## Try the demo

The demo is a scripted lesson in a small practice spreadsheet. It needs no API key and sends nothing over the internet. You need Windows 10 (version 2004 or later) or Windows 11, and Python 3.10 or later.

```powershell
git clone https://github.com/Santhosh2006-09/screen-tutor.git
cd screen-tutor
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m screentutor --demo
```

## Use it with your own apps

The full version sends screenshots to the Claude API, which charges for each step. Sign in once, or set an API key:

```powershell
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
.venv\Scripts\python -m screentutor
```

1. Open the app you want to learn.
2. Type a goal, such as "How do I make a pivot table?", and press **Start**.
3. Do the highlighted step, then press **I did it** or Ctrl+Alt+N. The shortcut keeps menus open.

To use a different model, set `SCREEN_TUTOR_MODEL`.

## Do it for me (in progress)

In this mode you type a command and the app carries it out with your mouse and keyboard while you watch. For now it can only use the practice sheet or a Notepad window you choose. It has been tested with simulated AI replies, not yet with the live AI. The [PRD](docs/PRD.md) describes where it is going.

1. Start the app as above and choose **Do it for me**.
2. Choose what it may use, type a command and press **Start**.
3. Press **Ctrl+Alt+Q** to stop it. Move the mouse or press a key to pause it.

It asks before risky actions, and always refuses password boxes, terminals and administrator apps. It stops after 40 steps or about $1. Notepad reopens your earlier tabs, so save anything important before you let it use Notepad.

To watch the controls run a scripted task with no AI:

```powershell
.venv\Scripts\python -m screentutor --practice-run
```

## Privacy

**Teach me:** each time you press Start, I did it, Look again, Try again or the shortcut, one screenshot of your whole main screen is sent to the AI provider.

**Do it for me:** screenshots of your whole main screen are sent throughout the task. It asks for your consent first.

Close anything private before using either mode. Screen Tutor doesn't save screenshots, and the tutor never clicks or types. The practice run sends nothing over the internet.

## How it works

1. **Capture:** it takes a screenshot of the main screen. The tutor's own windows are excluded from it.
2. **Decide:** the model gets your goal, the earlier steps and the new screenshot. It returns one step in a fixed format, with a box around the control to use. It checks the screen each time, so it can notice a missed step.
3. **Point:** the box is converted from image pixels to screen pixels and drawn on a transparent window that lets clicks pass through.

| File | What it does |
|---|---|
| `screentutor/app.py` | Tutor window and highlight |
| `screentutor/tutor.py` | Prompt, API call and error messages |
| `screentutor/geometry.py` | Image and screen coordinates |
| `screentutor/windows.py` | Windows features tkinter lacks |
| `screentutor/practice.py` | Practice spreadsheet and demo lesson |
| `screentutor/policy.py` | Rules for what may run, must ask or is refused |
| `screentutor/inspector.py` | Finds the app and control an action would reach |
| `screentutor/control.py`, `watch.py` | Stop, pause and noticing the user's own input |
| `screentutor/driver.py` | Checks each action, then clicks or types |
| `screentutor/agent.py` | Works through a task with the AI, within step and cost limits |
| `screentutor/doer.py` | "Do it for me" page |
| `screentutor/autopilot.py` | Scripted practice run |

## Limits

- It only sees the main monitor.
- The AI can misread a screen or point to the wrong place, so read each step before you follow it.

## Tests

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

The live tests use your real mouse and keyboard for about a minute, so keep your hands off:

```powershell
.venv\Scripts\python -m pytest -m live
```

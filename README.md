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

## Privacy

Each time you press Start, I did it, Look again, Try again or the shortcut, one screenshot of your whole main screen is sent to the AI provider. Close anything private first. Screen Tutor doesn't save screenshots, and it never clicks or types.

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

## Limits

- It only sees the main monitor.
- The AI can misread a screen or point to the wrong place, so read each step before you follow it.

## Tests

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

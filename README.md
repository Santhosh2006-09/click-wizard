# Click Wizard

Click Wizard helps with Windows apps in three ways. **In the background** does what you say while you keep using your PC. **Teach me** shows you where to click, one step at a time. **Do it for me** uses your apps and files to finish a task while you watch.

![Click Wizard highlighting the PivotTable button in a practice spreadsheet](docs/demo.png)

## Download

**[Download Click Wizard for Windows](https://github.com/Santhosh2006-09/click-wizard/releases/latest/download/ClickWizard-Windows.zip)** (37 MB, Windows 10 version 2004 or later, or Windows 11)

1. Right-click the zip, choose **Extract All**, and open the `ClickWizard` folder.
2. Open **ClickWizard.exe** and choose **Yes** to install it.
3. Set up an AI: [free on your PC](#run-it-free-on-your-pc), or Claude, which charges for use.

Windows may warn that the publisher is unknown, because the app is not signed. If you would rather not run it, you can [build it yourself](#build-it-as-an-app) from the code here. This is an early version: check its work, and try it on files you don't mind losing.

## Try the demo

The demo is a scripted lesson in a small practice spreadsheet. It needs no API key and sends nothing over the internet. You need Windows 10 (version 2004 or later) or Windows 11, and Python 3.12 or later.

```powershell
git clone https://github.com/Santhosh2006-09/click-wizard.git
cd click-wizard
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m screentutor --demo
```

## Run it free on your PC

**In the background** can use a free AI model that runs on your own PC, with no account and no cost. Your commands, files and apps are not sent to an AI provider. It needs about 7 GB of disk space, and a graphics card with 8 GB of memory is recommended.

1. Install [Ollama](https://ollama.com/download).
2. Download the model:

   ```powershell
   ollama pull qwen3.5:9b
   ```

3. Start Click Wizard and choose **Do it for me**, then **More**, **Settings**, and set the AI model to **Free, on this PC**.

On a laptop with an RTX 4060, most short tasks took 7 to 25 seconds. The first one after a break takes longer, about 90 seconds in one test, because the model has to load. It is unloaded after 2 minutes without use, which frees about 6 GB of graphics memory.

It is a small model and makes mistakes. In 21 runs of simple sums, Calculator ended on the right number 18 times, and a few runs took over a minute because it kept starting again. Check anything that matters. It works from text only, so **Teach me** and the on-screen modes still need Claude.

## Build it as an app

This makes a Windows app that runs without Python and installs it for your user. No administrator rights are needed.

```powershell
.venv\Scripts\python -m pip install -e ".[build]"
.venv\Scripts\python packaging/build.py
dist\ClickWizard\ClickWizard.exe --install --listen
```

It adds desktop and Start menu shortcuts, starts with Windows, and appears in **Settings**, **Apps**, where you can remove it. If the free AI is already downloaded, a new install uses it. Leave out `--listen` to keep the microphone off until you hold the keys. The build also makes `dist\ClickWizard-Windows.zip`, the file to share.

## Teach me: use it with your own apps

The full version sends screenshots to the Claude API, which charges for each step. Sign in once, or set an API key:

```powershell
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
.venv\Scripts\python -m screentutor
```

1. Open the app you want to learn.
2. Type a goal, such as "How do I make a pivot table?", and press **Start**.
3. Do the highlighted step, then press **I did it** or Ctrl+Alt+N. The shortcut keeps menus open.

To use a different model, set `SCREEN_TUTOR_MODEL`.

## Do it for me

![The Do it for me window asking to use Excel](docs/do-it.png)

**This mode is new. It has been tested with scripted AI replies, not yet with Claude itself.** Start with the practice sheet or files you don't mind losing.

1. Start the app as above and choose **Do it for me**.
2. Type or speak a request and press **Start**. To work with files, press **Folder** first and choose one.
3. Say yes or no when it asks to use an app or do something risky.
4. Move the mouse to pause it. Press **Ctrl+Alt+Q** to stop it.

You can send new instructions while it works, and follow-ups afterwards. It can also:

- Read and search PDF, Word, Excel, PowerPoint and text files
- Move and rename files, with undo
- Answer questions about your screen without touching anything
- Save tasks, including blanks to fill in such as `{subject}`, and offer to run one later
- Turn what it did into a written guide
- Read results aloud

It always refuses password boxes, payments, terminals and administrator apps. It stops after 40 steps or about $1 per command, and $20 a month. You can change these under **More**, then **Settings**. The [PRD](docs/PRD.md) explains the rules and what is still untested.

To watch the controls run a scripted task with no AI:

```powershell
.venv\Scripts\python -m screentutor --practice-run
```

## In the background

**Also new.** A few short tasks have worked with the free AI. It has not been tested with Claude yet. It has no window, only an icon near the clock.

```powershell
.venv\Scripts\screen-tutor-background
```

1. Hold **Ctrl+Alt+V**, say what you want done, and let go.
2. Say yes or no when a small message asks to use an app or folder, or to do something risky.
3. Keep working. A message tells you when it is done. **Ctrl+Alt+Q** stops it.

**Without the keys:** right-click the icon and tick **Listen for "Click Wizard"**. Then say "Click Wizard", wait for the beep, and say what you want done. "Screen Tutor" also wakes it. Hearing its name never approves anything: you still press the button.

In tests with two computer voices, it heard "Click Wizard" in 11 of 12 clips and "Screen Tutor" in all 12, with no false alarms in 72 clips of ordinary talk. It has not been measured with real voices or background noise yet. The microphone stays on while this is ticked.

It works on files directly, including making and editing Word and Excel files, and presses the buttons of other apps without your mouse. Apps it opens stay off screen until it finishes. Some apps, such as games and drawing apps, only work with the real mouse, so it asks before using that. Click the icon to open the full window, or right-click it to quit.

Speech recognition is the offline one built into Windows. Check the message that shows what it heard.

## Privacy

**Teach me:** each time you press Start, I did it, Look again, Try again or the shortcut, one screenshot of your whole main screen is sent to the AI provider.

**In the background with the free AI:** nothing is sent to an AI provider.

**In the background with Claude:** your commands, the text and controls of the apps it uses, and the files it opens are sent. Sometimes a picture of one app's window is sent too. Your whole screen is sent only if you allow the mouse.

**Do it for me:** screenshots of your whole main screen are sent throughout the task. If you choose a folder, its file names and the files the AI opens are sent too. It asks for your consent first. Speech is handled by Windows on your PC. While it listens for its name, the sound is not saved or sent anywhere. Settings and an activity log are kept in `%LOCALAPPDATA%\ScreenTutor`.

Close anything private before using either mode. Click Wizard doesn't save screenshots, and Teach me never clicks or types. The practice run sends nothing over the internet.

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
| `screentutor/local.py` | Runs the free AI on this PC through Ollama |
| `screentutor/apps.py` | Finds and opens apps by name |
| `screentutor/look.py` | Colours, fonts and controls, in light and dark |
| `screentutor/background.py` | Uses apps without the mouse or screen |
| `screentutor/quiet.py`, `tray.py`, `popup.py` | Icon, hold-to-talk and small messages |
| `screentutor/files.py`, `documents.py`, `office.py` | File work in one folder, undo, search, and Word and Excel files |
| `screentutor/install.py`, `packaging/` | Building and installing the app |
| `screentutor/voice.py`, `tasks.py`, `store.py` | Speech and its trigger words, saved tasks and guides, settings and log |
| `screentutor/doer.py` | "Do it for me" page |
| `screentutor/autopilot.py` | Scripted practice run |

## Limits

- It only sees the main monitor.
- The list of risky button names is in English, so in other languages turn on **Ask me before every action**.
- The AI can misread a screen or point to the wrong place, so read each step before you follow it.

## Tests

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

The live tests use your real mouse and keyboard for about three minutes, so keep your hands off:

```powershell
.venv\Scripts\python -m pytest -m live
```

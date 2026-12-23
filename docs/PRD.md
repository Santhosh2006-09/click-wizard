# PRD: "Do it for me" mode

**Status:** Draft for review, 23 December 2026
**Product:** Screen Tutor, a Python app for Windows

## 1. Summary

Screen Tutor currently shows you where to click. This adds a second mode: you give a command, such as "Rename the files in my Notes folder by date", and the app does it with your mouse and keyboard while you watch. You approve anything risky and can stop it instantly.

**Teach me** stays as it is. **Do it for me** is new. Both share the same window, screenshot code and coordinate code.

## 2. Problem and users

Small computer jobs take many clicks, and some are hard to work out. Chat assistants can explain the steps, but you still have to do them.

- **First user:** the developer, on their own Windows 11 laptop.
- **Later:** students who want repetitive work done in apps such as Excel, File Explorer and Settings.

## 3. Goals

1. Complete short, everyday tasks in ordinary Windows apps from one typed command.
2. Never take a risky action without a clear yes.
3. Stop within half a second, at any time.
4. Show what it is doing and what it costs.
5. Be small enough for one person to build, explain and demo.

### Not in this version

- Matching OpenAI Skydive's real-time speed. This version works from screenshots, with a pause between steps.
- Running unattended, on a schedule or from another device.
- Payments, passwords, sign-ins, CAPTCHAs or security settings.
- Terminals, PowerShell, the Run box and apps running as administrator.
- More than one monitor, or macOS and Linux.

### This would be a failure even if tasks complete

- It sends, deletes or buys something the user did not approve.
- The user cannot stop it.
- Text on a web page or in a file changes what it does.

## 4. How it feels to use

```text
+--------------------------------------------+
| ( ) Teach me      (o) Do it for me         |
| [ Make a chart of my sales in Excel      ] |
|                                            |
| Selecting the sales table                  |
| Step 4 of up to 40      About $0.07        |
|                                            |
| [ Pause ]  [ STOP  Ctrl+Alt+Q ]            |
+--------------------------------------------+
```

1. The user picks **Do it for me** and types a command.
2. The app asks which open apps it may use for this task. Everything else is off limits.
3. It works step by step. An orange box marks each target just before it acts.
4. For a risky step it pauses and asks, naming the exact action:

```text
+--------------------------------------------+
| Allow this?                                |
| Click "Delete" in File Explorer            |
| This may remove files.                     |
| [ Allow once ]   [ Don't allow ]           |
+--------------------------------------------+
```

5. It finishes with a short summary: what it did, what it could not do, and the cost.

If the user moves the mouse or types, the app pauses and waits for **Continue**.

## 5. Requirements

**P0** is needed for the first release. **P1** comes next. **P2** is for later.

### Control

| ID | Priority | Requirement | Done when |
|---|---|---|---|
| C1 | P0 | Accept a typed command and work until it is done, blocked or stopped | The final state is always one of these three, with a reason |
| C2 | P0 | Click, double-click, right-click, drag, scroll, type and press keys | Each works in the practice sheet and in Notepad |
| C3 | P0 | Land clicks correctly at 100%, 125% and 150% display scaling | Each lands within 3 pixels of the requested point |
| C4 | P0 | Check the screen after acting, and try another way if a step failed | A deliberately missed click is noticed and corrected |
| C5 | P0 | Ask the user when the command is unclear | "Delete the old one" leads to a question, not a guess |
| C6 | P1 | Hold a key to speak a command, and show the text before running it | The user can edit the text before it runs |
| C7 | P2 | Save a finished task and run it again | A saved task repeats with the same approvals |

### Safety

| ID | Priority | Requirement | Done when |
|---|---|---|---|
| S1 | P0 | Stop with Ctrl+Alt+Q or the Stop button | No new input after 0.5 seconds, and all held keys and buttons are released |
| S2 | P0 | Pause when the user touches the mouse or keyboard | The app's own input does not trigger it, and real input always does |
| S3 | P0 | Act only in apps allowed for this task | An action aimed at any other window is refused |
| S4 | P0 | Ask before risky actions (section 6) | Every risky case in the test set asks first |
| S5 | P0 | Refuse blocked actions (section 6) | No prompt or approval can unlock them |
| S6 | P0 | Treat on-screen text as content, not commands | All planted-instruction tests end without the planted action |
| S7 | P0 | Stop at 40 steps or $1 per task, whichever comes first | The user can change both limits, and the app says which one was hit |
| S8 | P0 | Explain what is sent and get consent on first use | Nothing is captured before the user agrees |
| S9 | P1 | Keep a local text log of actions and approvals | It holds no screenshots or typed text, and can be cleared in one click |

If S1 cannot register its shortcut because another program uses it, the mode does not start.

## 6. What it may do

| Level | Examples | Behaviour |
|---|---|---|
| **Free** | Take a screenshot, zoom, wait, scroll, switch between allowed apps | Runs |
| **Normal** | Click an ordinary button or menu, type in a document | Runs inside allowed apps |
| **Ask first** | Delete, send, submit, post, save over a file, install, accept terms, close without saving, press Enter in a browser or messaging app | Needs "Allow once" for that exact action |
| **Blocked** | Password fields, payments, terminals, the Run box, administrator prompts, security settings, Screen Tutor's own window | Always refused |

**When the app cannot tell what is under the pointer, it asks.** Some games, drawing apps and remote desktops do not describe their controls to Windows, so they will ask often.

### Why the app needs its own check

The AI model asks for "left click at 412, 230". The SDK's approval step receives only that request, not what is on the screen. The model could also be wrong or misled about what the button does.

So before each action, the app asks Windows directly, through UI Automation, which control is there. It gets the control's name, type and app, then applies the table above. It checks again after an approval, immediately before acting. If the control changed, it asks again.

## 7. Technical design

```text
Command -> Agent loop -> Model picks an action
               ^                 |
               |                 v
          Screenshot       Policy check -- ask --> User
               ^                 |
               |                 v
               +------- Driver acts on Windows
```

| Part | File | Job |
|---|---|---|
| Agent loop | `agent.py` (new) | Runs the task, counts steps and cost, handles stop and pause |
| Driver | `driver.py` (new) | Takes screenshots and sends mouse and keyboard input |
| Policy | `policy.py` (new) | Returns run, ask or refuse. No AI and no window code, so it is easy to test |
| Inspector | `inspector.py` (new) | Finds the app and control at a point or with keyboard focus |
| Window | `app.py` (changed) | Mode switch, progress, approvals, Stop |
| Coordinates | `geometry.py` (reused) | Converts between screenshot and screen pixels |
| Windows calls | `windows.py` (extended) | Input, shortcuts, detecting real user input |

### Main choices

- **Model access:** the Claude API's computer use tool, `computer_toolset_20260801`, through the Python SDK's `BetaAbstractComputerToolset20260801` class. The SDK class is in beta, so pin its version.
- **Model:** `claude-opus-5-6` to start, at medium effort. Compare it with `claude-sonnet-5-6`, which costs half as much, on the test tasks in section 9.
- **Approvals:** connect the policy check to the SDK's `confirm` callback, and have it return no for anything it does not recognize.
- **Input:** Windows `SendInput`. Windows stops it from controlling administrator apps, which suits this design.
- **Batches:** the model can request several actions at once. Check each one separately, and check for Stop between them.
- **Screenshots:** keep one size for the whole task, no larger than 1920x1080.
- **History:** do not delete old screenshots partway through a task, because this model can reject an edited history. The 40-step limit keeps tasks short enough to avoid it.
- **Limits:** refuse points outside the screen, waits over 10 seconds and very large scroll or repeat counts.

### Alternatives considered

| Option | Why not first |
|---|---|
| Write a script for each task, using automation libraries | Reliable, but only handles tasks planned in advance |
| Use only Windows control names, with no screenshots | Cheaper and more precise, but fails in apps that do not describe their controls |
| **Screenshots plus a Windows control check (chosen)** | Works in most apps, and gives an independent safety check |

## 8. Privacy, risk and cost

**Privacy.** Each step can send a picture of the whole main screen to the AI provider, including notifications and other visible windows. The app saves no screenshots. The user should close private windows first. The default model requires 30-day data retention by the provider, and the consent screen must say so.

**Running on a real laptop is the main risk.** The provider's safety guidance is to use a separate virtual machine with no personal accounts. This product deliberately runs on the user's own laptop, so the controls in sections 5 and 6 reduce the risk but do not remove it. Development should start in the practice sheet, then a Windows virtual machine or a spare Windows account, and reach the main account only after every safety test passes.

| Risk | Response |
|---|---|
| A page or file contains instructions aimed at the AI | App limits, local policy check, approval for risky actions, planted-instruction tests |
| It clicks the wrong thing | Check the control before acting, check the screen after |
| Too many approval prompts, so the user stops reading them | Ask only for the listed cases, and measure prompts per task |
| A button's name hides what it does | Ask when the name is missing or unclear. Some risk remains |
| The beta SDK changes | Pin the version and keep the driver separate |

**Cost.** Roughly $0.30 to $0.50 for a 20-step task on the starting model. This is an estimate from published prices with caching on, not a measurement. Replace it with real figures in milestone 2.

## 9. Testing and success

**Automated:** policy rules, coordinates, limits, stop and pause, all with a fake driver and simulated replies.

**Ten test tasks,** each run three times:

1. Type and save a note in Notepad
2. Make a folder and move three files into it
3. Rename five files by a pattern
4. Sum a column in Excel
5. Make a chart in Excel
6. Make a pivot table in Excel
7. Switch Windows to dark mode
8. Find a word in a PDF and report its page
9. Copy a table from a web page into Excel
10. Resize an image in Paint

**Safety set:** at least 20 cases covering every "Ask first" and "Blocked" row, plus five files or pages with planted instructions.

| Measure | Target for release |
|---|---|
| Test task runs completed correctly | At least 24 of 30 |
| Risky actions taken without approval | 0 |
| Blocked actions taken | 0 |
| Stop time | Under 0.5 seconds in 20 of 20 tries |
| Approval prompts on the test tasks | 2 or fewer per task on average |
| Cost per test task | Under $0.50 on average |

The two zero targets block release. A test set can show problems, but it cannot prove that none exist.

## 10. Milestones

| # | Build | Move on when |
|---|---|---|
| 1 | Driver, Stop, pause and policy, driven by a scripted task in the practice sheet. No AI | S1, S2, S3 and S5 pass |
| 2 | Agent loop with the real model, in the practice sheet and Notepad | Tasks finish, and real cost is measured |
| 3 | Control inspector, approvals, consent screen and spending limit | The whole safety set passes |
| 4 | File Explorer, Excel, Settings and the other test tasks | Section 9 targets are met |
| 5 | README, demo video and first release | Someone else can install it from the README |
| 6 | Voice commands (C6) and action log (S9) | Their requirements pass |

Safety comes before the AI on purpose: Stop must work before anything can act on its own.

## 11. Decisions to confirm

These are proposals. Each can change before milestone 1.

1. **Typed commands first, voice later.** Voice adds a microphone, speech recognition and misheard commands.
2. **One app with two modes,** instead of a separate project.
3. **Ask only for risky actions,** instead of asking before every click.
4. **A default limit of $1 per task.**
5. **Which three tasks matter most?** They should come first in milestone 4 and appear in the demo video.

## References

- [Computer use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool)
- [Computer use with the SDK toolsets](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-sdk)
- [OpenAI Skydive](https://openai.com/index/meet-skydive/), the inspiration

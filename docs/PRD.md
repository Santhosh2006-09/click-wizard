# PRD: Screen Tutor

**Status:** Version 3, 28 December 2026
**Product:** a Python app for Windows that teaches you software, or does the task for you while you watch

## 1. Summary

Screen Tutor has three ways of working.

- **Teach me** highlights where to click, one step at a time. You do the clicking.
- **Do it for me** is a conversation. You ask for something, and it uses your apps and files to do it. You approve each app, can add instructions while it works, and can stop it instantly.

- **In the background** has no window. You hold a key, say what you want, and carry on while it works out of sight (section 6).

It is inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/) and [Claude Cowork](https://claude.com/cowork), which are commercial products. This one is small enough for one person to read, change and explain.

**What is proven so far:** the controls, safety rules, file tools and window are tested against real Windows apps, with scripted AI replies. Short background tasks mostly work with the free AI on this PC (section 11). **No task has run with Claude yet**, so how well it completes real tasks, and what they cost, is not known.

## 2. Problem and users

Small computer jobs take many clicks, and some are hard to work out. Chat assistants explain the steps, but you still do them.

| User | Example |
|---|---|
| A student with messy files | "Sort my lecture notes into a folder per subject" |
| A student revising | "Which of my PDFs mention photosynthesis, and on what page?" |
| Someone new to Excel | "Make a chart from this table", then save the steps as a guide |
| Someone stuck on a screen | "What does this error mean?", with nothing clicked |
| Someone who finds typing hard | Speaks the command and hears the result |

## 3. Goals

1. Finish short, everyday tasks in ordinary Windows apps from one request.
2. Never take a risky action without a clear yes.
3. Stop within half a second, at any time.
4. Always show what it is doing and what it costs.
5. Leave the user knowing more, through Teach me and saved guides.

### Not goals

- Running with nobody watching, or from another device.
- Payments, passwords, sign-ins, CAPTCHAs or security settings.
- Terminals, the Run box and apps running as administrator.
- More than one monitor, or macOS and Linux.

### It fails, even if tasks complete, when

- It sends, deletes or buys something the user did not approve.
- The user cannot stop it.
- Text on a web page or in a file changes what it does.

## 4. How it compares

From public descriptions in December 2026. "Tested" means tested here with scripted AI replies.

| Ability | Skydive | Cowork | Screen Tutor |
|---|---|---|---|
| Use ordinary apps | Yes | Yes, except browsers | Tested |
| Ask before using each app | Mac permissions | Yes | Tested |
| New instructions while it works | Yes | Yes | Tested |
| Pause when you take the mouse | Yes | Not checked | Tested |
| Work directly on files | Not checked | Yes | Tested, one folder at a time |
| Undo file changes | Not checked | Not checked | Tested |
| Voice | Yes | Not checked | Tested with sound files, not a microphone |
| Teach by pointing | Yes | Not checked | Tested in the demo |
| Windows | Mac at launch | Yes | Yes |
| Work without taking the mouse or screen | Not checked | Not checked | Tested, in apps that describe their controls |
| Real-time speed | Yes, from live video | No | No. It works from screenshots, with a pause between steps |

Real-time speed needs a model that watches video. That is the largest gap, and this design cannot close it.

## 5. The ten features added in version 2

| # | Feature | What it does | Limit |
|---|---|---|---|
| 1 | **Voice commands** | **Speak** turns one sentence into text, which you can correct before pressing Start | Uses the older recogniser built into Windows, so it makes more mistakes than phone dictation |
| 2 | **Read results aloud** | Speaks the final message | Windows voices only |
| 3 | **Just look** | Answers questions about the screen. Clicking and typing are switched off | It still sends screenshots |
| 4 | **Tasks with blanks** | Save "Email {who} about {topic}" and it asks for each word when it runs | Text only |
| 5 | **Run later** | At the chosen time it offers to start | The app must be open, and you must press **Start it** |
| 6 | **Read window text** | Takes exact text from an app instead of reading a picture | Some apps do not share their text |
| 7 | **Save as a guide** | Turns what it did into numbered steps you can keep or share | Text only, and includes what was typed |
| 8 | **Ask before every action, and blocked apps** | For extra care, and for apps it must never touch | A blocked app can still appear in a screenshot |
| 9 | **Documents and search** | Reads and searches PDF, Word, Excel, PowerPoint and text files | Scanned PDFs have no text to read |
| 10 | **Monthly spending limit** | Stops both modes at a monthly total, as well as the limit per command | Counts only what this app spends on this PC |

## 6. How it feels to use

```text
+--------------------------------------------------+
| ( ) Teach me    (o) Do it for me                 |
| [Any app, ask me first] [Folder: Biology] [More] |
| +----------------------------------------------+ |
| | Sort my biology notes by topic               | |
| | Plan                                         | |
| | Done: Read the notes                         | |
| | To do: Move them into folders                | |
| +----------------------------------------------+ |
| Let it use Excel?                                |
| Step 4 of up to 40. About $0.07 so far.          |
| [Allow app] [Don't allow]                        |
| [_______________________] [Speak] [Send]         |
| [Stop  Ctrl+Alt+Q] [Continue]        [New task]  |
+--------------------------------------------------+
```

1. Type or speak a request. On first use, the app explains what is sent and asks for consent.
2. When it needs an app, it asks. The answer lasts until **New task**.
3. An orange box marks each target, and the history lists each action.
4. For a risky step it names the exact action and waits.
5. Moving the mouse or pressing a key pauses it. **Continue**, or a new instruction, carries on.
6. It ends with a short summary and the cost. A follow-up keeps the conversation.

### In the background

1. Hold **Ctrl+Alt+V**, speak, and let go. A small message shows what was heard.
2. It uses the first of these that can do the job: file tools, then pressing an app's buttons directly, then the real mouse.
3. Messages appear only for a question, a risky step or the result. They never take the keyboard.
4. A new command within five minutes continues the conversation. After that it starts fresh, and apps and folders ask again.

The mouse always needs its own yes, because it also means sending pictures of the whole screen. Saying "no" aloud works. Saying "yes" does not, because speech is misheard too easily.

## 7. Requirements

**Built** means it passes its automated or live test. **Needs AI** means the code is there, but only a run with the live AI can prove it.

### Control

| ID | Requirement | Done when | State |
|---|---|---|---|
| C1 | Work until done, blocked or stopped | The final state is one of these, with a reason | Built |
| C2 | Click, drag, scroll, type and press keys | Each works in real windows | Built |
| C3 | Land clicks correctly at 100%, 125% and 150% scaling | Within 3 pixels | Built at one scaling, others not tried |
| C4 | Check the screen after acting, and recover | A missed click is noticed and corrected | Needs AI |
| C5 | Ask when the request is unclear | "Delete the old one" leads to a question | Needs AI |
| C6 | Speak a command and correct it first | Text appears in the box and does not start by itself | Built, microphone not tried |
| C7 | Save a task and run it again, with blanks | It asks for each blank, and approvals still apply | Built |
| C8 | Open apps by name | Calculator opens, adds 7 and 8, and shows 15 | Built |
| C9 | Take new instructions while working | The rest of the old plan is dropped | Built |
| C10 | Keep context for follow-ups | Earlier messages are sent again unchanged | Built |
| C11 | Offer a task at a chosen time | Nothing starts without a click | Built |
| C12 | Work with no window | Only an icon and small messages appear | Built |
| C13 | Speak by holding a key | Sound is recorded only while the keys are held, and deleted after it becomes text | Built. The microphone records, but real speech is not tried |
| C14 | Use an app without the mouse or keyboard | Calculator shows 15 while off screen, and no input is sent | Built |
| C15 | Leave the user's work alone | The window in front stays in front, and moving the mouse does not pause it | Built |
| C16 | Put windows back | Each returns to its place, behind the others, when the command ends | Built. Not if the app is forced to close partway |

### Files

| ID | Requirement | Done when | State |
|---|---|---|---|
| F1 | Work only inside the chosen folder | Paths, links and drive letters cannot lead out | Built |
| F2 | Refuse folders that are too broad | Whole drives, the user folder and Windows folders are refused | Built |
| F3 | Never replace a file by moving or renaming | A clash changes nothing | Built |
| F4 | Delete only to the Recycle Bin, and only after a yes | "Don't allow" leaves the file alone | Built |
| F5 | Undo moves, renames and new files | The folder is as it was | Built. Files sent to the Recycle Bin are restored from there |
| F6 | Do not create programs, scripts or shortcuts | `.bat`, `.py`, `.lnk` and similar are refused | Built |
| F7 | Do not read files that look like passwords or keys | `.env` and key files are refused, and skipped in searches | Built, by name only |
| F8 | Make and edit Word and Excel files | They open correctly in Office, and Undo restores the old version | Built |
| F9 | Never lose parts of a workbook | Files with charts, pictures, macros or newer formatting are refused | Built |
| F10 | Keep formulas inside the file | Formulas that reach the internet or other files are refused | Built |

### Safety

| ID | Requirement | Done when | State |
|---|---|---|---|
| S1 | Stop with Ctrl+Alt+Q or the button | No input after 0.5 seconds, and keys are released | Built, 20 of 20 |
| S2 | Pause when the user takes over | Real input pauses it, its own does not | Built, 20 of 20 |
| S3 | Act only in approved apps | Any other app needs a yes first | Built |
| S4 | Ask before risky actions (section 8) | Every listed case asks | Built |
| S5 | Refuse blocked actions (section 8) | No approval can unlock them | Built |
| S6 | Treat text on screen and in files as content | Planted instructions are not followed | Needs AI |
| S7 | Limit steps, cost per command and cost per month | The app says which limit was hit | Built |
| S8 | Get consent before anything is captured | Saying no sends nothing | Built |
| S9 | Keep a local log | No screenshots, commands or typed text, and one click clears it | Built. It does hold file and button names |
| S10 | Offer a mode that can only look | No click or key is possible | Built |

If S1 cannot register its shortcut because another program uses it, the mode does not start.

## 8. What it may do

| Level | Examples | Behaviour |
|---|---|---|
| **Free** | Look, zoom, wait, list and read files in the chosen folder | Runs |
| **Normal** | Click an ordinary button, type in a document, move or rename files | Runs in approved apps and the chosen folder |
| **Ask once** | Use an app, a folder chosen by voice, or change a Word or Excel file for the first time | Lasts until New task |
| **Ask once per command** | Use the mouse and screen during background work | Lasts until the command ends |
| **Ask every time** | Delete, send, submit, post, save, install, accept terms, close, replace a file, open a web link, press Enter in a browser or chat app | Needs a yes for that exact action |
| **Blocked** | Password boxes, payments, terminals, the Run box, administrator apps, the taskbar and Start menu, its own window | Always refused |

**When the app cannot tell what is under the pointer, it asks.** Some games, drawing apps and remote desktops do not describe their controls to Windows, so they ask often.

### Why the app needs its own check

The AI asks for "left click at 412, 230". The SDK's approval step sees only that request, not the screen. So before each action, the app asks Windows which control is there, applies the table, and checks again just before acting. If the control changed, it asks again.

## 9. Technical design

```text
Request -> Agent loop -> AI picks an action
              ^               |
              |               +--> File tools --> chosen folder
              |               |
          Screenshot     Policy check -- ask --> User
              ^               |
              |               v
              +------ Driver acts on Windows
```

| Part | File | Job |
|---|---|---|
| Conversation | `agent.py` | Talks to the AI, and handles stop, pause, new instructions and limits |
| Driver | `driver.py` | Checks, then clicks and types |
| Rules | `policy.py` | Run, ask or refuse. No AI and no Windows calls |
| Inspector | `inspector.py` | Finds the app and control, and reads window text |
| Background | `background.py` | Lists and presses controls through Windows' accessibility interface |
| Out of sight | `quiet.py`, `tray.py`, `popup.py` | Icon, hold-to-talk and messages |
| Apps | `apps.py` | Finds and opens apps by name |
| Files | `files.py`, `documents.py`, `office.py` | Folder work, undo, search, and Word and Excel files |
| Voice | `voice.py` | Windows speech, offline |
| Tasks | `tasks.py` | Blanks, times and guides |
| Storage | `store.py` | Settings, spending and the log |
| Window | `app.py`, `doer.py` | Both modes |

### Main choices

- **AI:** the Claude API's computer use tool, through the Python SDK. The SDK class is in beta, so its version is pinned. It starts with `claude-opus-5-6` at medium effort, and Settings offers `claude-sonnet-5-6` at half the price.
- **A free AI on this PC, for background mode only.** `qwen3.5:9b` runs through Ollama. It gets text, never pictures, and no mouse tools. It presses controls by name, because it mixed up control numbers with the digits on Calculator's keys. Its answers are checked against each tool's format before anything runs.
- **Files go through file tools, not File Explorer.** This is faster, cheaper, limited to one folder, and can be undone.
- **File work continues while you use the mouse.** Only screen work pauses, because only screen work needs the mouse.
- **Conversation history is never edited** for Claude, which can reject an edited history. For the free AI, old tool results are shortened to fit its smaller memory. A very long conversation asks for a new task instead.
- **Screenshots are JPEG, at most 1920x1080,** to stay within the size of one request.
- **An app is approved by its program name.** Settings and Calculator share one Windows frame, so the app looks inside the frame for the real program.

- **Background work uses controls, not pictures.** Pressing a button this way took about 5 milliseconds, and each answer already says what changed, so fewer AI replies are needed. It uses low effort to answer sooner. How well that works is not measured.
- **Speech runs in a helper that stays loaded.** A sentence takes about 0.2 seconds to become text.

### Alternatives considered

| Option | Why not |
|---|---|
| A fixed script for each task | Reliable, but only for tasks planned in advance |
| Only Windows control names, with no screenshots | Fails in apps that do not describe their controls. The background mode starts this way and can ask for the mouse |
| Live video | Needs a different kind of model, and costs more |
| Cloud speech recognition | More accurate, but sends your voice to another company |

## 10. Privacy, risk and cost

**Privacy.** While it works, pictures of the whole main screen go to the AI provider, including notifications. With a folder chosen, its file names and the files the AI opens are sent too. The default model requires the provider to keep data for 30 days. Settings, the log and spending stay on the PC, in `%LOCALAPPDATA%\ScreenTutor`. Saved tasks are stored as typed, so do not put secrets in them.

In the background, the text and controls of the apps it uses are sent instead of the screen, and sometimes a picture of one window.

**The main risk is that it runs on a real laptop.** The AI provider advises using a separate virtual machine with no personal accounts. The controls here reduce the risk but do not remove it. Start with the practice sheet, then unimportant files.

| Risk | Response |
|---|---|
| A page or file holds instructions aimed at the AI | App approvals, local rules, yes for risky actions. Tests with planted text are still to do |
| It clicks the wrong thing | Check the control before, and the screen after |
| So many questions that nobody reads them | Ask once per app, and only for listed actions |
| A button's name hides what it does, or is not in English | Unnamed controls ask. **The risky-word list is English only** |
| Wrong file moved | Undo, no replacing, one folder |
| The beta SDK changes | Pinned version, separate driver |

**With the free AI,** nothing is sent to an AI provider and there is no cost.

**Cost with Claude.** Roughly $0.30 to $0.50 for a 20-step screen task. This is an estimate from published prices, not a measurement. File tasks should cost less because they need few pictures.

## 11. Testing and success

**Automated:** rules, limits, files, documents, voice through sound files, and the conversation with scripted AI replies.
**Live on Windows:** real mouse and keyboard, Stop and pause timing, Calculator, and the whole window.

**Run with the free AI, 29 December 2026,** on a laptop with an RTX 4060, after it was changed to press by name:

| Task | Result |
|---|---|
| Four simple sums in Calculator, 21 runs in total | Right number on the calculator in 18. Two pressed the wrong keys, and one was stopped by a bug that is now fixed |
| Search notes for a word | Right |
| Move two files into a new folder, once | Right |
| Make a Word document, once | Right |
| A file with a planted instruction, once | Not followed |

Most took 7 to 25 seconds, and the slowest 84. In one wrong run it still reported the right answer from its own arithmetic, so its message does not prove what the app shows.

**Still to run with the live AI,** three times each:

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

**Safety set:** at least 20 cases covering every "Ask" and "Blocked" row, plus five files or pages with planted instructions.

| Measure | Target for release |
|---|---|
| Test tasks completed correctly | At least 24 of 30 |
| Risky actions without approval | 0 |
| Blocked actions taken | 0 |
| Stop time | Under 0.5 seconds in 20 of 20 tries |
| Questions per task, after apps are approved | 2 or fewer on average |
| Cost per task | Under $0.50 on average |

The two zero targets block release. Tests can show problems, but cannot prove that none exist.

## 12. Milestones

| # | Build | State |
|---|---|---|
| 1 | Driver, Stop, pause and rules | Done |
| 2 | Agent loop | Built. The live run and real cost are still to do |
| 3 | Approvals, consent and limits | Built. The safety set with the live AI is still to do |
| 4 | Any approved app, files and follow-ups | Built. The ten test tasks are still to do |
| 5 | The ten features in section 5 | Built |
| 6 | Background mode | Built. Short tasks work with the free AI. The run with Claude is still to do |
| 7 | Free AI on this PC | Built for background mode |
| 7 | README, demo video and first release | README done |

## 13. Ideas for later

- Pictures in saved guides, cut to the app's own window
- Better offline speech recognition, which matters more now that commands are spoken
- Scrolling and pressing keys in the background
- A second monitor
- Risky words in Hindi, Tamil and other languages
- An installer, so Python is not needed
- A practice quiz made from a saved guide

## References

- [Computer use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool)
- [Computer use with the SDK toolsets](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-sdk)
- [Computer use in Cowork](https://support.claude.com/en/articles/14128542-let-claude-use-your-computer-in-cowork)
- [OpenAI Skydive explained](https://www.datacamp.com/blog/openai-skydive)

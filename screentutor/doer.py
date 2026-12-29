"""The "Do it for me" page: a conversation with an AI that can use your PC."""

import os
import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

from . import inspector, local, look, tasks, voice, windows
from .agent import (
    DEFAULT_MODEL, OPEN_APP, PRICES, READ_WINDOW, SHOW_PLAN, Agent, AgentError, Limits, cost_of,
)
from .apps import AppOpener
from .autopilot import Sheet
from .background import BACKGROUND_TOOLS, BY_NAME, Background
from .control import RunControl, Stopped
from .driver import Driver, Refused
from .files import FILE_TOOLS, Files
from .store import Log, Settings, Spending
from .watch import Watch, WatchError

BACK = "In the background"
ANY = "Any app, ask me first"
PRACTICE = "Practice sheet only"
LOOK = "Just look, touch nothing"
EXAMPLES = {
    BACK: ("Open Calculator and work out 15% of 2,480", "Sort my Downloads by file type",
           "Make a Word file with three facts about Mars"),
    ANY: ("Open Calculator and work out 15% of 2,480", "Which of my notes mention photosynthesis?",
          "Make a chart from the table in Excel"),
    LOOK: ("What does this error mean?", "Explain the chart on my screen", "Which button exports this?"),
    PRACTICE: ("Make a pivot table of the sales", "Write which region sold the most in the notes box"),
}
HINTS = {BACK: "Keep using your PC. Ctrl+Alt+Q stops it.",
         ANY: "Move the mouse or press a key to pause it. Ctrl+Alt+Q stops it.",
         LOOK: "It is only looking. Ctrl+Alt+Q stops it.", PRACTICE: "Move the mouse or press a key to pause it. Ctrl+Alt+Q stops it."}
IDLE_HINT = "Ctrl+Alt+N brings this window up from any app."
MODELS = {"claude-opus-5-6": "Opus 5.6, more capable", "claude-sonnet-5-6": "Sonnet 5.6, half the price",
          local.MODEL: "Free, on this PC"}
ONLY_BACKGROUND = "The free AI only works in the background. Choose that above, or pick Claude in Settings."
CONSENT = (
    "While a task runs, pictures of your whole main screen are sent to Anthropic, the AI provider, "
    "which may keep them for 30 days. That includes notifications and any other window you can see. "
    "If you choose a folder, its file names and the text files the AI opens are sent too.\n\n"
    "The app will use your real mouse and keyboard. Close anything private first.\n\nContinue?"
)
CONSENT_BACKGROUND = (
    "Your commands, the text and controls of the apps it uses, and the files it opens are sent to Anthropic, "
    "the AI provider, which may keep them for 30 days. Sometimes a picture of one app's window is sent too. "
    "Your speech stays on this PC. It asks before using each app and folder."
)
OPEN_HIDDEN = OPEN_APP | {"description": "Open an app out of sight and list its controls. Give the name shown in the "
                          "Start menu, such as Excel or Calculator. An app that is already open is used where it is."}
DOING = {"click": "Clicking", "double_click": "Double-clicking", "right_click": "Right-clicking",
         "drag": "Dragging", "scroll": "Scrolling", "move": "Pointing at"}


def describe(action, target) -> str:
    name = target.name.strip()[:60]
    if action.kind == "type":
        return "Typing"
    if action.kind == "key":
        return f"Pressing {action.text}"
    return f'{DOING[action.kind]} "{name}"' if name else DOING[action.kind]


def question_for(action, target, reason) -> str:
    app = target.app.removesuffix(".exe").capitalize()
    where = f'"{target.name.strip()[:60]}"' if target.name.strip() else "a control with no name"
    text = " ".join(action.text.split())
    text = text if len(text) <= 120 else text[:120] + "..."
    what = {"type": f'Type "{text}" into {where}', "key": f"Press {action.text}"}.get(
        action.kind, f"{action.kind.replace('_', '-').capitalize()} {where}")
    return f"Allow this?\n{what} in {app}\n{reason}"


class DoPage:
    def __init__(self, root, highlight, client=None):
        self.root, self.highlight, self.client = root, highlight, client
        self.messages = queue.Queue()
        self.answers = queue.Queue()
        self.settings, self.log, self.spending = Settings.load(), Log(), Spending()
        self.speaker = voice.Speaker()
        self.listening = False
        self.due = None  # a task for later whose time has come
        self.control = None  # set while a task runs
        self.thread = None
        self.on_event = lambda *_event: None  # told about every update, for running out of sight
        self.extra_handles = []  # other windows of ours to keep out of the way
        self.sheet = None
        self.agreed = False
        self.fresh_history = False  # true while it only holds the examples
        self.asking = ""  # "approve", "ask" or "later" while a question is open
        self.new_conversation()
        self._build()
        self.poll()

    def new_conversation(self):
        """Forget what was said, and every app and folder that was allowed."""
        self.agent = None
        self.allowed = set()
        self.last_window = 0
        self.background = Background(self.allow_mouse, self.approve_step)
        self.files = Files(self.approve_files, self.changed, self.check_stop)
        self.command = self.result = ""
        self.steps = []  # (app, instruction) for a guide

    def _build(self):
        self.page = page = tk.Frame(self.root, bg=look.PAPER)
        self.gap = gap = look.px(self.root, 8)

        row = tk.Frame(page, bg=look.PAPER)
        row.pack(fill="x", pady=(0, gap))
        self.choice = tk.StringVar(page, value=ANY)
        scopes, self.more_items = look.menu(page), look.menu(page, postcommand=self.fill_menu)
        for name in (BACK, ANY, LOOK, PRACTICE):
            scopes.add_radiobutton(label=name, variable=self.choice, value=name, command=self.new_task,
                                   selectcolor=look.INK)
        self.scope = look.menu_button(row, ANY, scopes)
        self.choice.trace_add("write", lambda *_: self.scope.say(self.choice.get()))
        self.scope.pack(side="left")
        self.folder = look.Button(row, "Folder", self.choose_folder, small=True)
        self.folder.pack(side="left", padx=gap)
        self.more = look.menu_button(row, "More", self.more_items, kind="quiet")
        self.more.pack(side="right")

        # The parts below are packed from the bottom, so a small window squeezes the history and not the buttons.
        self.hint = look.label(page, IDLE_HINT, look.SMALL, look.MUTED)
        self.hint.pack(side="bottom", fill="x", pady=(round(1.25 * gap), 0))
        self.buttons = buttons = tk.Frame(page, bg=look.PAPER)
        self.halt = look.Button(buttons, "Stop", self.stop, "danger")
        self.go = look.Button(buttons, "Continue", self.resume, "primary", state="disabled")
        self.fresh = look.Button(buttons, "New task", self.new_task)
        self.numbers = look.label(buttons, "", look.SMALL, look.MUTED)
        self.numbers.pack(side="right")

        self.writing = tk.Frame(page, bg=look.PAPER)
        self.writing.pack(side="bottom", fill="x", pady=(round(1.25 * gap), 0))
        self.main = look.Button(self.writing, "Start", self.send, "primary")
        self.main.pack(side="right", padx=(gap, 0))
        self.speak = look.Button(self.writing, "Speak", self.listen)
        self.speak.pack(side="right", padx=(gap, 0))
        self.field = field = look.Field(self.writing, "What do you want done?")
        field.pack(side="left", fill="x", expand=True)
        self.entry = field.entry
        self.entry.bind("<Return>", lambda _event: self.send())

        self.card = look.Panel(page, look.PAPER)
        self.message = look.label(self.card, font=look.NORMAL)
        self.message.pack(fill="x")
        look.wrap_to_fit(self.message)
        self.approval = tk.Frame(self.card, bg=look.PAPER)
        self.yes = look.Button(self.approval, "Allow once", lambda: self.answer(True), "primary")
        self.no = look.Button(self.approval, "Don't allow", lambda: self.answer(False))
        self.yes.pack(side="left", padx=(0, gap))
        self.no.pack(side="left")

        self.holder = tk.Frame(page, bg=look.PAPER)
        self.holder.pack(fill="both", expand=True)
        self.history = tk.Text(self.holder, width=48, height=12, font=look.NORMAL, bg=look.PAPER, fg=look.INK,
                               relief="flat", bd=0, wrap="word", padx=0, pady=gap // 2, state="disabled",
                               spacing2=gap // 4, spacing3=gap // 2, cursor="arrow", takefocus=False,
                               highlightthickness=0, selectbackground=look.COLOURS["soft_hover"],
                               selectforeground=look.INK, inactiveselectbackground=look.COLOURS["soft_hover"])
        self.bar = look.scroll_bar(self.holder, self.history.yview)
        self.history.configure(yscrollcommand=self.scrolled)
        self.history.pack(side="left", fill="both", expand=True)
        self.history.tag_configure("you", font=look.STRONG, spacing1=round(1.5 * gap))
        self.history.tag_configure("step", foreground=look.MUTED, font=("Segoe UI", 10))
        self.history.tag_configure("result", spacing1=gap)
        self.history.bind("<Configure>", lambda _event: self.history.see("end"))
        self.welcome = tk.Frame(self.holder, bg=look.PAPER)
        self.show_examples()
        self.show_buttons()
        self.moving = None
        page.bind("<Configure>", lambda _event: self.keep_on_screen())

    @property
    def running(self):
        return self.control is not None

    def keep_on_screen(self):
        """Check once after the size has settled. Checking during the layout could start another layout."""
        def check():
            self.moving = None
            windows.keep_on_screen(self.root)

        if not self.moving:
            self.moving = self.root.after(30, check)

    def scrolled(self, first, last):
        """Show the scroll bar only when there is something to scroll."""
        self.bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.bar.pack_forget()
        elif not self.bar.winfo_ismapped():
            self.bar.pack(side="right", fill="y", before=self.history)

    def show_examples(self):
        """What to try, in place of an empty history."""
        for old in self.welcome.winfo_children():
            old.destroy()
        look.label(self.welcome, "Try one of these", look.HEADING).pack(fill="x", pady=(self.gap, self.gap // 2))

        def use(text):
            self.entry.delete(0, "end")
            self.entry.insert(0, text)
            self.entry.focus_set()

        for text in EXAMPLES[self.choice.get()]:
            look.Button(self.welcome, text, lambda t=text: use(t), small=True).pack(anchor="w", pady=(self.gap // 2, 0))
        self.welcome.place(relwidth=1, relheight=1)
        self.welcome.lift()
        self.fresh_history = True

    def say(self, text):
        """The line above the text box. It turns orange when it is a question."""
        self.message.configure(text=text)
        waiting = bool(self.asking)
        fill = look.COLOURS["ask"] if waiting else look.PAPER
        if self.card.fill != fill:
            self.card.paint(fill, look.COLOURS["accent"] if waiting else "")
            self.card.configure(padx=round(1.5 * self.gap) if waiting else 0)
        if text and not self.card.winfo_manager():
            self.card.pack(side="bottom", fill="x", before=self.holder, pady=(self.gap, 0))
        elif not text:
            self.card.pack_forget()

    def count(self, text):
        self.numbers.configure(text=text)

    def show_buttons(self):
        """Only the buttons that do something right now."""
        paused = bool(self.control and self.control.paused and not self.control.stopped and not self.asking)
        wanted = ([self.halt] + [self.go] * paused) if self.running else [] if self.fresh_history else [self.fresh]
        self.go.configure(state="normal" if paused else "disabled")
        if wanted != getattr(self, "shown", None):
            self.shown = wanted
            for button in (self.halt, self.go, self.fresh):
                button.pack_forget()
            for button in wanted:
                button.pack(side="left", padx=(0, self.gap))
            if wanted:
                self.buttons.pack(side="bottom", fill="x", pady=(round(1.25 * self.gap), 0), after=self.hint)
            else:
                self.buttons.pack_forget()
        self.field.ask("Add a message" if self.running else
                       "What do you want done?" if self.fresh_history else "Ask for something else")
        self.hint.configure(text=HINTS[self.choice.get()] if self.running else IDLE_HINT)

    def write(self, text, tag="result"):
        self.history.configure(state="normal")
        if self.fresh_history:
            self.history.delete("1.0", "end")
            self.welcome.place_forget()
            self.fresh_history = False
        self.history.insert("end", ("\n" if self.history.index("end-1c") != "1.0" else "") + text, tag)
        self.history.configure(state="disabled")
        self.history.see("end")

    # The More menu

    def fill_menu(self):
        items = self.more_items
        items.delete(0, "end")
        idle = "disabled" if self.running else "normal"
        for name, command in sorted(self.settings.tasks.items()):
            items.add_command(label=f"Run: {name}", state=idle, command=lambda c=command: self.run_saved(c))
        if self.settings.tasks:
            remove = look.menu(items)
            for name in sorted(self.settings.tasks):
                remove.add_command(label=name, command=lambda n=name: self.forget_task(n))
            items.add_cascade(label="Remove a saved task", menu=remove)
            items.add_separator()
        items.add_command(label="Save as a task", command=self.save_task)
        items.add_command(label="Run later", command=self.run_later)
        if self.settings.later:
            cancel = look.menu(items)
            for entry in self.settings.later:
                label = f"{datetime.fromisoformat(entry[0]):%d %b %H:%M}  {entry[1][:40]}"
                cancel.add_command(label=label, command=lambda e=entry: self.cancel_later(e))
            items.add_cascade(label="Cancel a later task", menu=cancel)
        items.add_command(label="Save what it did as a guide", command=self.save_guide,
                          state=idle if self.result else "disabled")
        items.add_command(label=f"Undo file changes ({len(self.files.changes)})", command=self.undo_files,
                          state=idle if self.files.changes else "disabled")
        items.add_separator()
        items.add_command(label="Settings", command=self.open_settings, state=idle)
        items.add_command(label="Open activity log", command=self.open_log)
        items.add_command(label="Clear activity log", command=self.clear_log)

    def save_task(self):
        command = self.entry.get().strip() or self.command
        if not command:
            self.say("Type the command first, then save it.")
            return
        name = look.ask_text(
            "Save task", f"{command[:200]}\n\nTip: a word in {{braces}} is asked for each time it runs.\n\n"
            "Name for this task:", self.root)
        if name and name.strip():
            self.keep_task(name.strip()[:40], command)

    def keep_task(self, name, command):
        self.settings.tasks[name] = command
        self._save_settings(f'Saved "{name}". Run it from More.')

    def forget_task(self, name):
        self.settings.tasks.pop(name, None)
        self._save_settings(f'Removed "{name}".')

    def run_saved(self, command):
        values = {}
        for name in tasks.blanks(command):
            value = look.ask_text("Fill in", f"{name}:", self.root)
            if not value:
                return
            values[name] = value
        self.start(tasks.fill(command, values))

    def run_later(self):
        command = self.entry.get().strip()
        if not command:
            self.say("Type the command first, then choose a time.")
            return
        text = look.ask_text("Run later", "Minutes from now, such as 20, or a time, such as 18:30.\n"
                                      "This window must be open then. It asks before it starts.", self.root)
        if text:
            self.add_later(command, text)

    def add_later(self, command, text):
        try:
            due = tasks.when(text)
        except ValueError as error:
            self.say(str(error))
            return
        self.settings.later.append([due.isoformat(timespec="seconds"), command])
        self.entry.delete(0, "end")
        self._save_settings(f"It will ask to start at {due:%H:%M}.")

    def cancel_later(self, entry):
        if entry in self.settings.later:
            self.settings.later.remove(entry)
            self._save_settings("Cancelled.")

    def offer_due(self):
        """When a later task is due, ask. Nothing starts on its own."""
        now = datetime.now().isoformat()
        entry = next((e for e in self.settings.later if e[0] <= now), None)
        if self.running or self.asking or not entry:
            return
        self.settings.later.remove(entry)
        self._save_settings("")
        self.due, self.asking = entry[1], "later"
        self.show_page()
        question = f"It is time for this task. Start it?\n{self.due[:200]}"
        self.say(question)
        self.on_event("later", question)
        self.yes.configure(text="Start it")
        self.approval.pack(fill="x", pady=(round(1.25 * self.gap), 0))
        if self.root.state() != "withdrawn":
            self.root.deiconify()
            self.root.lift()

    def save_guide(self):
        path = filedialog.asksaveasfilename(parent=self.root, title="Save the guide", defaultextension=".md",
                                            filetypes=[("Markdown", "*.md")], initialfile="Guide.md")
        if path:
            self.write_guide(path)

    def write_guide(self, path):
        try:
            Path(path).write_text(tasks.guide(self.command, self.steps, self.result), "utf-8")
            self.say("Guide saved. It includes the text that was typed, so check it before sharing.")
        except OSError as error:
            self.say(f"Could not save: {error.strerror}.")

    def _save_settings(self, message):
        try:
            self.settings.save()
            self.say(message)
        except OSError as error:
            self.say(f"Could not save: {error.strerror}.")

    def undo_files(self):
        self.write(self.files.undo())

    def open_log(self):
        if self.log.path.exists():
            os.startfile(self.log.path)
        else:
            self.say("The activity log is empty.")

    def clear_log(self):
        self.log.clear()
        self.say("Activity log cleared.")

    def open_settings(self):
        gap = self.gap
        window = tk.Toplevel(self.root, padx=round(2.5 * gap), pady=2 * gap)
        window.title("Settings")
        look.dress(window)
        window.transient(self.root)
        window.attributes("-topmost", True)
        window.resizable(False, False)
        settings = self.settings
        window.boxes = []

        def heading(text, note=""):
            look.label(window, text, look.STRONG).pack(fill="x", pady=(2 * gap if window.boxes else 0, gap // 2))
            if note:
                look.label(window, note, look.SMALL, look.MUTED).pack(fill="x", pady=(0, gap // 2))

        def amount(text, value, before=""):
            row = tk.Frame(window, bg=look.PAPER)
            row.pack(fill="x", pady=gap // 4)
            look.label(row, text).pack(side="left", padx=(0, 6 * gap))
            field = look.Field(row, font=look.NORMAL, width=6, justify="right")
            field.pack(side="right")
            look.label(row, before, colour=look.MUTED).pack(side="right", padx=gap)
            field.entry.insert(0, value)
            window.boxes.append(field.entry)
            return field.entry

        heading("Limits", f"Spent this month: about ${self.spending.this_month():.2f}")
        steps = amount("Steps per command", settings.steps)
        dollars = amount("Spending per command", f"{settings.dollars:g}", "$")
        month = amount("Spending per month", f"{settings.month_dollars:g}", "$")

        heading("Apps it may never use", "Separate names with commas")
        field = look.Field(window, "WhatsApp, Slack", look.NORMAL)
        field.pack(fill="x")
        blocked = field.entry
        blocked.insert(0, ", ".join(settings.blocked))
        window.boxes.append(blocked)

        heading("AI model", "The free one is slower and less capable, and only works in the background")
        model = tk.StringVar(window, value=settings.model or DEFAULT_MODEL)
        choices = look.menu(window)
        picker = look.menu_button(window, MODELS.get(model.get(), model.get()), choices)
        for name in PRICES:
            choices.add_radiobutton(label=MODELS.get(name, name), variable=model, value=name, selectcolor=look.INK,
                                    command=lambda n=name: picker.say(MODELS.get(n, n)))
        picker.pack(anchor="w")

        heading("While it works")
        careful, aloud = (tk.BooleanVar(window, value=v) for v in (settings.careful, settings.read_aloud))
        look.Tick(window, "Ask me before every action", careful).pack(fill="x", pady=gap // 4)
        look.Tick(window, "Read results aloud", aloud).pack(fill="x", pady=gap // 4)
        problem = look.label(window, "", look.NORMAL, look.COLOURS["danger"], wraplength=look.px(window, 330))

        def save():
            try:
                settings.set_limits(steps.get(), dollars.get())
                settings.set_month(month.get())
            except ValueError as error:
                known = str(error).startswith(("Steps", "The "))
                problem.configure(text=str(error) if known else "Limits must be numbers.")
                problem.pack(fill="x", pady=(gap, 0), before=row)
                return
            settings.model = model.get()
            settings.blocked = [name.strip() for name in blocked.get().split(",") if name.strip()]
            settings.careful, settings.read_aloud = careful.get(), aloud.get()
            if not aloud.get():
                self.speaker.hush()
            self._save_settings("Settings saved. A new model is used from the next new task.")
            window.destroy()

        row = tk.Frame(window, bg=look.PAPER)
        row.pack(fill="x", pady=(2 * gap, 0))
        window.save = look.Button(row, "Save", save, "primary")
        window.save.pack(side="right")
        look.Button(row, "Cancel", window.destroy).pack(side="right", padx=gap)
        window.bind("<Escape>", lambda _event: window.destroy())
        windows.hide_from_screenshots(window)
        windows.keep_on_screen(window)
        return window

    # Buttons

    def choose_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Choose a folder it may work in", mustexist=True)
        if path:
            self.use_folder(path)

    def use_folder(self, path):
        try:
            self.files.choose(path)
        except Refused as reason:
            self.say(str(reason))
            return
        self.folder.configure(text=f"Folder: {self.files.root.name[:18]}")
        self.write(f"It may use {self.files.root}", "step")

    def new_task(self):
        if self.running:
            return
        self.new_conversation()
        self.folder.configure(text="Folder", state="normal" if self.choice.get() in (ANY, BACK) else "disabled")
        self.history.configure(state="normal")
        self.history.delete("1.0", "end")
        self.history.configure(state="disabled")
        self.show_examples()
        self.show_buttons()
        self.say("")
        self.count("")

    @property
    def model(self):
        return os.environ.get("SCREEN_TUTOR_MODEL") or self.settings.model or DEFAULT_MODEL

    @property
    def free(self):
        """Whether the next command runs on this PC. A conversation keeps the AI it started with."""
        return self.agent.free if self.agent else self.model == local.MODEL

    def send(self, text=""):
        """Start, add an instruction, or answer a question, whichever fits."""
        text = text or self.entry.get().strip()
        if not text:
            self.say("Type something first.")
            return
        if not self.running:
            self.start(text)
            return
        self.entry.delete(0, "end")
        self.write(text, "you")
        if self.asking == "ask":
            self.answers.put(text)
            return
        self.agent_note(text)
        if self.asking == "approve":
            self.answers.put(False)  # a new instruction replaces the action that was waiting
        self.resume()

    def agent_note(self, text):
        if self.agent:
            self.agent.add_note(text)
        else:
            self.early.append(text)

    def start(self, command):
        if self.running:
            return
        # Agreeing to send one app's text is not agreeing to send the whole screen, so these are separate.
        hidden = self.choice.get() == BACK
        if self.free and not hidden:
            self.say(ONLY_BACKGROUND)
            return
        if not self.free and not (self.settings.background_ok if hidden else self.agreed):
            if not messagebox.askokcancel("Before it starts", CONSENT_BACKGROUND if hidden else CONSENT,
                                          parent=self.root):
                return
            if hidden:
                self.settings.background_ok = True
                self._save_settings("")
            else:
                self.agreed = True
        self.speaker.hush()
        self.command, self.result, self.steps = command, "", []
        self.entry.delete(0, "end")
        self.write(command, "you")
        self.control = RunControl()
        self.early = []
        self.handle = windows._handle(self.root)
        self.main.configure(text="Send")
        self.main.set_kind("secondary")  # nothing is waiting to be started
        self.show_buttons()
        for control in (self.scope, self.folder, self.fresh):
            control.configure(state="disabled")
        self.say("Starting...")
        self.count("")
        self.answers = queue.Queue()
        self.log.add("Task started")
        self.thread = threading.Thread(target=self.work, args=(command, self.choice.get(), self.control), daemon=True)
        self.thread.start()

    def stop(self):
        if self.control:
            self.control.stop()

    def resume(self):
        if self.control:
            self.control.resume()
            self.say("Continuing...")

    def answer(self, value):
        if self.asking != "later":
            self.answers.put(value)
            return
        self.asking = ""
        self.approval.pack_forget()
        self.say("")
        if value:
            self.start(self.due)

    def listen(self):
        """Put one spoken sentence in the text box, where the user can correct it first."""
        if self.listening:
            return
        self.listening = True
        self.speaker.hush()
        self.speak.configure(text="Listening", state="disabled")

        def work():
            try:
                self.tell("heard", voice.listen(), "")
            except (voice.VoiceError, OSError) as error:
                self.tell("heard", "", str(error))

        threading.Thread(target=work, daemon=True).start()

    def show_page(self):
        if self.mode.get() != "do":
            self.mode.set("do")
            self.switch()

    def shortcut(self):
        """Ctrl+Alt+N: come to the front, ready to type."""
        windows.show(windows._handle(self.root))
        self.entry.focus_force()

    def check_stop(self):
        if self.control and self.control.stopped:
            raise Stopped(self.control.stop_reason)

    # The task, on its own thread

    def tell(self, kind, *values):
        self.messages.put((kind, *values))

    def wait_for_answer(self, kind, text, otherwise, yes="Allow once"):
        while not self.answers.empty():
            self.answers.get()
        self.tell(kind, text, yes)
        try:
            while not self.control.stopped:
                try:
                    return self.answers.get(timeout=0.05)
                except queue.Empty:
                    pass
            return otherwise
        finally:
            self.tell("answered")

    def approve(self, action, target, reason):
        yes = self.wait_for_answer("approve", question_for(action, target, reason), False)
        self.log.add(f"{'Allowed' if yes else 'Did not allow'}: {describe(action, target)} in {target.app}")
        return yes

    def approve_app(self, name):
        text = f"Let it use {name}?\nIt can then click and type there until you press New task."
        yes = self.wait_for_answer("approve", text, False, "Allow app")
        self.log.add(f"{'Allowed' if yes else 'Did not allow'} app: {name}")
        return yes

    def approve_step(self, question):
        with self.control.user_turn():
            yes = self.wait_for_answer("approve", question, False)
        self.log.add(f"{'Allowed' if yes else 'Did not allow'}: {question.splitlines()[0]}")
        return yes

    def allow_mouse(self, reason):
        with self.control.user_turn():
            yes = self.wait_for_answer(
                "approve", f"Let it use your mouse and screen for this?\n{reason}\nPictures of your whole main screen "
                "are sent to the AI until this command ends, so close anything private.", False, "Allow mouse")
            self.control.shares_mouse = self.control.shares_mouse or yes  # now it waits for the user's hands
        self.log.add(f"{'Allowed' if yes else 'Did not allow'}: use the mouse")
        return yes

    def approve_files(self, question):
        with self.control.user_turn():
            yes = self.wait_for_answer("approve", question, False)
        self.log.add(f"{'Allowed' if yes else 'Did not allow'}: {question}")
        return yes

    def changed(self, text):
        self.tell("step", text)
        self.log.add(text)

    def acting(self, action, target):
        self.last_window = target.window
        app = target.app.removesuffix(".exe").capitalize()
        self.steps.append((app, tasks.instruction(action, target)))
        self.tell("step", describe(action, target))
        self.log.add(f"{describe(action, target)} in {target.app}")

    def ask(self, question):
        window = inspector.foreground()
        answer = self.wait_for_answer("ask", question, "")
        if self.control.shares_mouse:
            windows.bring_back(window)
        return answer

    def show_plan(self, stages):
        lines = [f"{'\u2713' if s['done'] else '\u25cb'}  {s['text']}" for s in stages[:20]]
        self.tell("step", "Plan\n" + "\n".join(lines))
        return "Shown."

    def back_to_work(self):
        if self.last_window and windows.exists(self.last_window):
            windows.show(self.last_window)

    def _spend(self, dollars):
        try:
            self.spending.add(dollars)
        except OSError:
            pass

    def _agent(self, driver, control, name, opener):
        extra, hidden = {}, driver.in_background
        if hidden:
            extra = {"open_app": (OPEN_HIDDEN, opener.open)}
            extra |= {tool["name"]: (tool, getattr(self.background, tool["name"])) for tool in BACKGROUND_TOOLS}
        elif opener:
            extra = {"open_app": (OPEN_APP, opener.open), "show_plan": (SHOW_PLAN, self.show_plan),
                     "read_window": (READ_WINDOW, driver.read_window)}
        if opener:
            extra |= {tool["name"]: (tool, getattr(self.files, tool["name"])) for tool in FILE_TOOLS}
        if self.agent is None:
            self.agent = Agent(driver, control, name, self.ask, client=self.client,
                               model=self.model,
                               look_only=driver.look_only)
        agent = self.agent
        if hidden and agent.free:
            extra |= {name: (tool, getattr(self.background, f"{name}_named")) for name, tool in BY_NAME.items()}
        agent.notice = lambda text: self.tell("say", text)
        agent.driver, agent.control = driver, control
        if opener:
            agent.use(extra, hidden)
        agent.limits = limits = Limits(self.settings.steps, self.settings.dollars)
        agent.progress = lambda steps, spent: self.tell("numbers", steps, limits.steps, "Free." if agent.free
                                                        else f"About ${spent:.2f} so far.")
        agent.waiting = lambda: self.tell("say", "Paused. Send a message or press Continue.")
        agent.resumed = self.back_to_work
        agent.left = lambda: self.settings.month_dollars - self.spending.this_month()
        agent.spent = self._spend
        return agent

    def work(self, command, choice, control):
        cost = ""
        try:
            with Watch(control) as watch:
                hidden, look = choice == BACK, choice == LOOK
                allowed, any_app, name = self.allowed, hidden or choice == ANY, "the practice sheet"
                control.shares_mouse = not look and not hidden
                if choice == PRACTICE:
                    with control.user_turn():  # nothing is being clicked yet, so a moving mouse is no takeover
                        self.last_window, pid = self.open_practice(control)
                    allowed = {pid}
                if not hidden:
                    self.back_to_work()
                driver = Driver(control, watch, allowed, self.approve,
                                on_target=lambda x, y: self.tell("point", x, y), on_action=self.acting,
                                approve_app=self.approve_app if any_app else None,
                                make_room=self.make_room, in_background=hidden,
                                blocked=self.settings.blocked, careful=self.settings.careful, look_only=look)
                opener = AppOpener(driver) if any_app else None
                if hidden:
                    opener = AppOpener(driver, self.background.present, self.background.tuck_away)
                agent = self._agent(driver, control, name, opener)
                self.background.driver = driver
                while self.early:
                    agent.add_note(self.early.pop(0))
                if self.files.root and any_app:
                    command += f"\n\n(You may use the file tools in this folder: {self.files.root})"
                outcome = agent.run(command)
                cost = f"{outcome.steps} steps. " + ("Free." if agent.free else f"About ${outcome.cost:.2f}.")
                heading = {"done": "Done.", "blocked": "Could not finish.", "stopped": "Stopped.",
                           "answered": "Its answer:"}[outcome.status]
                self.result = outcome.message
                self.tell("end", f"{heading} {outcome.message}", cost)
                self.log.add(f"Task ended: {outcome.status}. {cost}")
        except Stopped as reason:
            self.tell("end", f"Stopped. {reason}", cost)
        except (AgentError, Refused, WatchError) as reason:
            self.tell("end", str(reason), cost)
        except Exception as error:  # never leave the window saying it is still running
            self.tell("end", f"Something went wrong: {error}", cost)
        finally:
            self.background.settle()

    def make_room(self, *points):
        for handle in (self.handle, *self.extra_handles):
            windows.move_off(handle, points)

    def open_practice(self, control):
        if not self.sheet or self.sheet.process.poll() is not None:
            self.sheet = Sheet()
        if not self.sheet.wait_until(lambda s: "notes" in s["boxes"], control, 10):
            raise Refused("The practice sheet did not open.")
        return self.sheet.state["window"], self.sheet.state["pid"]

    # Updates, on the window's thread

    def poll(self):
        while not self.messages.empty():
            kind, *values = self.messages.get()
            if kind == "say":
                self.say(values[0])
            elif kind == "step":
                self.say(values[0] if "\n" not in values[0] else "Working...")
                self.write(values[0], "step")
            elif kind == "numbers":
                steps, most, spent = values
                self.count(f"Step {steps} of up to {most}. {spent}")
            elif kind == "point":
                x, y = values
                self.highlight.show((x - 14, y - 14, x + 14, y + 14))
            elif kind in ("approve", "ask"):
                self.asking = kind
                self.say(values[0])
                if kind == "approve":
                    self.yes.configure(text=values[1])
                    self.approval.pack(fill="x", pady=(round(1.25 * self.gap), 0))
                else:
                    self.write(values[0])
                    self.entry.focus_force()
            elif kind == "answered":
                self.asking = ""
                self.approval.pack_forget()
                self.say("Working...")
            elif kind == "heard":
                self.heard(*values)
            elif kind == "end":
                self.finish(*values)
            self.on_event(kind, *values)
        paused = bool(self.control and self.control.paused and not self.control.stopped and not self.asking)
        if paused and self.go["state"] == "disabled":
            self.say("Paused. Send a message or press Continue.")
        if self.control and self.control.stopped:
            self.say("Stopping...")
        self.show_buttons()
        self.offer_due()
        self.root.after(40, self.poll)

    def heard(self, text, problem):
        self.listening = False
        self.speak.configure(text="Speak", state="normal")
        if text:
            space = " " if self.entry.get().strip() else ""
            self.entry.insert("end", space + text)
            self.entry.focus_force()
        else:
            self.say(problem or "Nothing was heard. Try again.")

    def finish(self, message, numbers):
        self.control = None
        self.highlight.clear()
        self.write(message)
        if self.settings.read_aloud:
            self.speaker.say(message)
        self.say("")
        self.count(numbers)
        self.main.configure(text="Start")
        self.main.set_kind("primary")
        self.entry.focus_set()
        for control in (self.scope, self.fresh):
            control.configure(state="normal")
        self.folder.configure(state="normal" if self.choice.get() in (ANY, BACK) else "disabled")
        # An instruction can arrive just as the task ends. After Stop, it must not restart anything.
        late = self.agent.take_notes() if self.agent else []
        if late and message.startswith("Done."):
            self.start("\n".join(late))

    def close(self):
        self.stop()
        if self.thread:
            self.thread.join(1)
        self.background.settle()  # in case the task is still waiting for the AI
        self.speaker.hush()
        if self.sheet:
            self.sheet.close()


def add_do_it_mode(root, tutor_app, client=None):
    """Put a mode switch above the tutor and add this page behind it."""
    page = DoPage(root, tutor_app.highlight, client)
    mode = tk.StringVar(value="teach")

    def switch():
        if page.running:
            mode.set("do")
        elif mode.get() == "do":
            tutor_app.stop()
            tutor_app.page.pack_forget()
            page.page.pack(fill="both", expand=True)
            root.resizable(True, True)
            root.minsize(look.px(root, 420), look.px(root, 400))
            page.entry.focus_set()
        else:
            page.page.pack_forget()
            root.minsize(1, 1)
            root.resizable(False, False)
            root.geometry("")  # back to the size its contents need
            tutor_app.page.pack(fill="both")
        tutor_app.active = mode.get() == "teach"

    tabs = look.Tabs(root, mode, (("Teach me", "teach"), ("Do it for me", "do")), switch)
    tabs.pack(anchor="w", pady=(0, 2 * page.gap), before=tutor_app.page)

    def close():
        page.close()
        root.after(150, root.destroy)

    root.protocol("WM_DELETE_WINDOW", close)
    tutor_app.other_shortcut = page.shortcut
    page.mode, page.switch = mode, switch
    tutor = tutor_app.tutor
    if hasattr(tutor, "spent"):
        tutor.spent = lambda model, usage: page._spend(cost_of(model, usage)) if model in PRICES else None
        tutor.allowed = lambda: page.spending.this_month() < page.settings.month_dollars
    return page

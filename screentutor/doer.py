"""The "Do it for me" page: a conversation with an AI that can use your PC."""

import os
import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import inspector, tasks, voice, windows
from .agent import (
    DEFAULT_MODEL, OPEN_APP, PRICES, READ_WINDOW, SHOW_PLAN, Agent, AgentError, Limits, cost_of,
)
from .app import ACCENT, INK, PAPER
from .apps import AppOpener
from .autopilot import Sheet
from .background import BACKGROUND_TOOLS, Background
from .control import RunControl, Stopped
from .driver import Driver, Refused
from .files import FILE_TOOLS, Files
from .store import Log, Settings, Spending
from .watch import Watch, WatchError

MUTED = "#5c636b"
STOP_RED = "#b3261e"
LINE = "#c9ced3"
BACK = "In the background"
ANY = "Any app, ask me first"
PRACTICE = "Practice sheet only"
LOOK = "Just look, touch nothing"
READY = "Type what you want done, then press Start."
EXAMPLES = """Try something like:
Open Calculator and work out 15% of 2,480
Sort the files in my folder by subject
Which of my notes mention photosynthesis?
Make a chart from the table in Excel"""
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
        self.page = page = tk.Frame(self.root, bg=PAPER)
        label = {"bg": PAPER, "fg": INK, "anchor": "w", "justify": "left"}
        small, font, big = ("Segoe UI", 10), ("Segoe UI", 11), ("Segoe UI", 12)
        plain = {"relief": "solid", "bd": 1, "bg": PAPER, "fg": INK}

        def menu(parent, **options):
            button = tk.Menubutton(parent, font=small, padx=8, pady=3, **plain, **options)
            items = tk.Menu(button, tearoff=False)
            button.configure(menu=items)
            return button, items

        row = tk.Frame(page, bg=PAPER)
        row.pack(fill="x", pady=(0, 8))
        self.choice = tk.StringVar(value=ANY)
        self.scope, items = menu(row, textvariable=self.choice)
        for name in (BACK, ANY, LOOK, PRACTICE):
            items.add_radiobutton(label=name, variable=self.choice, value=name, command=self.new_task)
        self.scope.pack(side="left")
        self.folder = tk.Button(row, text="Folder", font=small, padx=8, pady=1, command=self.choose_folder, **plain)
        self.folder.pack(side="left", padx=8)
        self.more, self.more_items = menu(row, text="More")
        self.more_items.configure(postcommand=self.fill_menu)
        self.more.pack(side="right")

        box = tk.Frame(page, bg=LINE, padx=1, pady=1)
        box.pack(fill="both", expand=True)
        self.history = tk.Text(box, width=46, height=11, font=font, bg=PAPER, fg=INK, relief="flat", wrap="word",
                               padx=10, pady=8, state="disabled", spacing3=4, cursor="arrow", takefocus=False)
        bar = ttk.Scrollbar(box, command=self.history.yview)
        self.history.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.history.pack(side="left", fill="both", expand=True)
        self.history.tag_configure("you", font=("Segoe UI", 11, "bold"), spacing1=8)
        self.history.tag_configure("step", foreground=MUTED, font=small)

        self.message = tk.Label(page, text=READY, font=big, wraplength=1, **label)
        self.message.pack(fill="x", pady=(10, 0))
        self.numbers = tk.Label(page, font=("Segoe UI", 9), **{**label, "fg": MUTED})
        self.numbers.pack(fill="x", pady=(2, 8))

        self.approval = tk.Frame(page, bg=PAPER)
        self.yes = tk.Button(self.approval, command=lambda: self.answer(True), font=font, padx=12, pady=4, **plain)
        self.no = tk.Button(self.approval, text="Don't allow", command=lambda: self.answer(False), font=font,
                            padx=12, pady=4, **plain)
        self.yes.pack(side="left", padx=(0, 8))
        self.no.pack(side="left")

        self.writing = tk.Frame(page, bg=PAPER)
        self.writing.pack(fill="x")
        self.main = tk.Button(self.writing, text="Start", command=self.send, bg=ACCENT, fg="white", width=7,
                              activeforeground="white", relief="flat", font=("Segoe UI", 11, "bold"), pady=3)
        self.main.pack(side="right", padx=(8, 0))
        self.speak = tk.Button(self.writing, text="Speak", command=self.listen, font=font, padx=8, pady=2, **plain)
        self.speak.pack(side="right", padx=(8, 0))
        self.entry = tk.Entry(self.writing, font=big, relief="solid", bd=1)
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.entry.bind("<Return>", lambda _event: self.send())

        buttons = tk.Frame(page, bg=PAPER)
        buttons.pack(fill="x", pady=(10, 0))
        flat = {"relief": "flat", "font": font, "padx": 12, "pady": 4}
        self.halt = tk.Button(buttons, text="Stop  Ctrl+Alt+Q", command=self.stop, state="disabled", **flat)
        self.halt.pack(side="left")
        self.go = tk.Button(buttons, text="Continue", command=self.resume, state="disabled", **flat)
        self.go.pack(side="left", padx=8)
        self.fresh = tk.Button(buttons, text="New task", command=self.new_task, **flat)
        self.fresh.pack(side="right")
        tk.Label(page, text="Move the mouse or press a key to pause it. Ctrl+Alt+N brings this window up.",
                 font=("Segoe UI", 9), **{**label, "fg": MUTED}).pack(fill="x", pady=(10, 0))
        self.history.bind("<Configure>", lambda e: self.message.configure(wraplength=max(200, e.width)))
        self.write(EXAMPLES, "step")
        self.fresh_history = True
        page.bind("<Configure>", lambda _event: self.root.after_idle(windows.keep_on_screen, self.root))

    @property
    def running(self):
        return self.control is not None

    def write(self, text, tag=""):
        self.history.configure(state="normal")
        if self.fresh_history:
            self.history.delete("1.0", "end")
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
            remove = tk.Menu(items, tearoff=False)
            for name in sorted(self.settings.tasks):
                remove.add_command(label=name, command=lambda n=name: self.forget_task(n))
            items.add_cascade(label="Remove a saved task", menu=remove)
            items.add_separator()
        items.add_command(label="Save as a task", command=self.save_task)
        items.add_command(label="Run later", command=self.run_later)
        if self.settings.later:
            cancel = tk.Menu(items, tearoff=False)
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
            self.message.configure(text="Type the command first, then save it.")
            return
        name = simpledialog.askstring(
            "Save task", f"{command[:200]}\n\nTip: a word in {{braces}} is asked for each time it runs.\n\n"
            "Name for this task:", parent=self.root)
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
            value = simpledialog.askstring("Fill in", f"{name}:", parent=self.root)
            if not value:
                return
            values[name] = value
        self.start(tasks.fill(command, values))

    def run_later(self):
        command = self.entry.get().strip()
        if not command:
            self.message.configure(text="Type the command first, then choose a time.")
            return
        text = simpledialog.askstring("Run later", "Minutes from now, such as 20, or a time, such as 18:30.\n"
                                      "This window must be open then. It asks before it starts.", parent=self.root)
        if text:
            self.add_later(command, text)

    def add_later(self, command, text):
        try:
            due = tasks.when(text)
        except ValueError as error:
            self.message.configure(text=str(error))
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
        self.message.configure(text=question)
        self.on_event("later", question)
        self.yes.configure(text="Start it")
        self.approval.pack(fill="x", pady=(0, 12), before=self.writing)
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
            self.message.configure(text="Guide saved. It includes the text that was typed, so check it before sharing.")
        except OSError as error:
            self.message.configure(text=f"Could not save: {error.strerror}.")

    def _save_settings(self, message):
        try:
            self.settings.save()
            self.message.configure(text=message)
        except OSError as error:
            self.message.configure(text=f"Could not save: {error.strerror}.")

    def undo_files(self):
        self.write(self.files.undo())

    def open_log(self):
        if self.log.path.exists():
            os.startfile(self.log.path)
        else:
            self.message.configure(text="The activity log is empty.")

    def clear_log(self):
        self.log.clear()
        self.message.configure(text="Activity log cleared.")

    def open_settings(self):
        window = tk.Toplevel(self.root, bg=PAPER, padx=18, pady=16)
        window.title("Settings")
        window.transient(self.root)
        window.attributes("-topmost", True)
        window.resizable(False, False)
        font = ("Segoe UI", 11)
        steps, dollars = tk.StringVar(value=self.settings.steps), tk.StringVar(value=f"{self.settings.dollars:g}")
        month = tk.StringVar(value=f"{self.settings.month_dollars:g}")
        blocked = tk.StringVar(value=", ".join(self.settings.blocked))
        careful = tk.BooleanVar(value=self.settings.careful)
        aloud = tk.BooleanVar(value=self.settings.read_aloud)
        model = tk.StringVar(value=self.settings.model or DEFAULT_MODEL)
        for row, (text, value) in enumerate((
                ("Most steps per command", steps), ("Most dollars per command", dollars),
                ("Most dollars per month", month), ("Apps it may never use", blocked))):
            tk.Label(window, text=text, bg=PAPER, fg=INK, font=font).grid(row=row, column=0, sticky="w", pady=4)
            tk.Entry(window, textvariable=value, width=20, font=font, relief="solid", bd=1).grid(
                row=row, column=1, sticky="e", padx=(12, 0), pady=4)
        tk.Label(window, text="AI model", bg=PAPER, fg=INK, font=font).grid(row=4, column=0, sticky="w", pady=4)
        ttk.Combobox(window, textvariable=model, values=list(PRICES), state="readonly", width=19, font=font).grid(
            row=4, column=1, sticky="e", padx=(12, 0), pady=4)
        for row, (text, value) in enumerate((("Ask me before every action", careful), ("Read results aloud", aloud)), 5):
            tk.Checkbutton(window, text=text, variable=value, bg=PAPER, fg=INK, activebackground=PAPER,
                           selectcolor=PAPER, font=font).grid(row=row, column=0, columnspan=2, sticky="w")
        tk.Label(window, text=f"Spent this month: about ${self.spending.this_month():.2f}. Separate app names "
                 "with commas.", bg=PAPER, fg=MUTED, font=("Segoe UI", 9)).grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))
        problem = tk.Label(window, bg=PAPER, fg=STOP_RED, font=("Segoe UI", 10), wraplength=360, justify="left")
        problem.grid(row=8, column=0, columnspan=2, sticky="w")

        def save():
            try:
                self.settings.set_limits(steps.get(), dollars.get())
                self.settings.set_month(month.get())
            except ValueError as error:
                known = str(error).startswith(("Steps", "The "))
                problem.configure(text=str(error) if known else "Use numbers only.")
                return
            self.settings.model = model.get()
            self.settings.blocked = [name.strip() for name in blocked.get().split(",") if name.strip()]
            self.settings.careful, self.settings.read_aloud = careful.get(), aloud.get()
            if not aloud.get():
                self.speaker.hush()
            self._save_settings("Settings saved. A new model is used from the next new task.")
            window.destroy()

        tk.Button(window, text="Save", command=save, bg=ACCENT, fg="white", activeforeground="white", relief="flat",
                  font=("Segoe UI", 11, "bold"), padx=16, pady=4).grid(row=9, column=1, sticky="e", pady=(10, 0))
        window.bind("<Escape>", lambda _event: window.destroy())
        windows.hide_from_screenshots(window)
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
            self.message.configure(text=str(reason))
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
        self.write(EXAMPLES, "step")
        self.fresh_history = True
        self.message.configure(text=READY)
        self.numbers.configure(text="")

    def send(self, text=""):
        """Start, add an instruction, or answer a question, whichever fits."""
        text = text or self.entry.get().strip()
        if not text:
            self.message.configure(text="Type something first.")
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
        if not (self.settings.background_ok if hidden else self.agreed):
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
        self.halt.configure(state="normal", bg=STOP_RED, fg="white")
        for control in (self.scope, self.folder, self.fresh):
            control.configure(state="disabled")
        self.message.configure(text="Starting...")
        self.numbers.configure(text="")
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
            self.message.configure(text="Continuing...")

    def answer(self, value):
        if self.asking != "later":
            self.answers.put(value)
            return
        self.asking = ""
        self.approval.pack_forget()
        self.message.configure(text=READY)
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
        lines = [f"{'Done' if s['done'] else 'To do'}: {s['text']}" for s in stages[:20]]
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
                               model=os.environ.get("SCREEN_TUTOR_MODEL") or self.settings.model or None,
                               look_only=driver.look_only)
        agent = self.agent
        agent.driver, agent.control = driver, control
        if opener:
            agent.use(extra, hidden)
        agent.limits = limits = Limits(self.settings.steps, self.settings.dollars)
        agent.progress = lambda steps, spent: self.tell("numbers", steps, limits.steps, spent)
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
                cost = f"{outcome.steps} steps. About ${outcome.cost:.2f}."
                heading = {"done": "Done.", "blocked": "Could not finish.", "stopped": "Stopped."}[outcome.status]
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
                self.message.configure(text=values[0])
            elif kind == "step":
                self.message.configure(text=values[0] if "\n" not in values[0] else "Working...")
                self.write(values[0], "step")
            elif kind == "numbers":
                steps, most, spent = values
                self.numbers.configure(text=f"Step {steps} of up to {most}. About ${spent:.2f} so far.")
            elif kind == "point":
                x, y = values
                self.highlight.show((x - 14, y - 14, x + 14, y + 14))
            elif kind in ("approve", "ask"):
                self.asking = kind
                self.message.configure(text=values[0])
                if kind == "approve":
                    self.yes.configure(text=values[1])
                    self.approval.pack(fill="x", pady=(0, 12), before=self.writing)
                else:
                    self.write(values[0])
                    self.entry.focus_force()
            elif kind == "answered":
                self.asking = ""
                self.approval.pack_forget()
                self.message.configure(text="Working...")
            elif kind == "heard":
                self.heard(*values)
            elif kind == "end":
                self.finish(*values)
            self.on_event(kind, *values)
        paused = bool(self.control and self.control.paused and not self.control.stopped and not self.asking)
        if paused and self.go["state"] == "disabled":
            self.message.configure(text="Paused. Send a message or press Continue.")
        if self.control and self.control.stopped:
            self.message.configure(text="Stopping...")
        self.go.configure(state="normal" if paused else "disabled")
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
            self.message.configure(text=problem or "Nothing was heard. Try again.")

    def finish(self, message, numbers):
        self.control = None
        self.highlight.clear()
        self.write(message)
        if self.settings.read_aloud:
            self.speaker.say(message)
        self.message.configure(text="Send a follow-up, or press New task." if self.agent else READY)
        self.numbers.configure(text=numbers)
        self.main.configure(text="Start")
        self.halt.configure(state="disabled", bg="SystemButtonFace", fg="SystemButtonText")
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
    row = tk.Frame(root, bg=PAPER)
    row.pack(fill="x", pady=(0, 10), before=tutor_app.page)

    def switch():
        if page.running:
            mode.set("do")
        elif mode.get() == "do":
            tutor_app.stop()
            tutor_app.page.pack_forget()
            page.page.pack(fill="both", expand=True)
            page.entry.focus_set()
        else:
            page.page.pack_forget()
            tutor_app.page.pack(fill="both")
        tutor_app.active = mode.get() == "teach"

    for text, value in (("Teach me", "teach"), ("Do it for me", "do")):
        tk.Radiobutton(row, text=text, value=value, variable=mode, command=switch, bg=PAPER, fg=INK,
                       activebackground=PAPER, selectcolor=PAPER, font=("Segoe UI", 11)).pack(
            side="left", padx=(0, 14))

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

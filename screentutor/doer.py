"""The "Do it for me" page: give a command, watch it happen, stay in charge."""

import queue
import threading
import tkinter as tk
from tkinter import messagebox

from . import inspector, windows
from .agent import Agent, AgentError, Limits
from .app import ACCENT, INK, PAPER
from .autopilot import Sheet
from .control import RunControl, Stopped
from .driver import Driver, Refused
from .watch import Watch, WatchError

MUTED = "#5c636b"
STOP_RED = "#b3261e"
PRACTICE = "Practice sheet"
READY = "Choose an app, type a command, then press Start."
CONSENT = (
    "While a task runs, pictures of your whole main screen are sent to Anthropic, the AI provider, "
    "which may keep them for 30 days. That includes notifications and any other window you can see.\n\n"
    "The app will use your real mouse and keyboard. Close anything private first.\n\nContinue?"
)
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
    what = {"type": f"Type into {where}", "key": f"Press {action.text}"}.get(
        action.kind, f"{action.kind.replace('_', '-').capitalize()} {where}")
    return f"Allow this?\n{what} in {app}\n{reason}"


class DoPage:
    def __init__(self, root, highlight, client=None):
        self.root, self.highlight, self.client = root, highlight, client
        self.messages = queue.Queue()
        self.answers = queue.Queue()
        self.control = None  # set while a task runs
        self.sheet = None
        self.agreed = False
        self.asking = False
        self.page = tk.Frame(root, bg=PAPER)
        label = {"bg": PAPER, "fg": INK, "anchor": "w", "justify": "left"}
        font, big = ("Segoe UI", 11), ("Segoe UI", 12)

        tk.Label(self.page, text="What should it do?", font=("Segoe UI", 10), **label).pack(fill="x")
        self.entry = tk.Entry(self.page, font=big, width=36, relief="solid", bd=1)
        self.entry.pack(fill="x", pady=(4, 8), ipady=4)
        self.entry.bind("<Return>", lambda _event: self.start())
        row = tk.Frame(self.page, bg=PAPER)
        row.pack(fill="x", pady=(0, 10))
        tk.Label(row, text="It may only use", font=("Segoe UI", 10), **label).pack(side="left")
        self.choice = tk.StringVar(value=PRACTICE)
        self.menu = tk.Menubutton(row, textvariable=self.choice, relief="solid", bd=1, bg=PAPER, fg=INK,
                                  font=("Segoe UI", 10), padx=8, pady=3, indicatoron=True)
        self.menu.pack(side="left", padx=8)
        self.options = tk.Menu(self.menu, tearoff=False, postcommand=self.list_apps)
        self.menu.configure(menu=self.options)
        self.apps = {PRACTICE: None}

        self.message = tk.Label(self.page, text=READY, font=big, wraplength=380, **label)
        self.message.pack(fill="x")
        self.numbers = tk.Label(self.page, font=("Segoe UI", 9), **{**label, "fg": MUTED})
        self.numbers.pack(fill="x", pady=(2, 10))

        self.approval = tk.Frame(self.page, bg=PAPER)
        for text, yes in (("Allow once", True), ("Don't allow", False)):
            tk.Button(self.approval, text=text, command=lambda y=yes: self.answer(y), relief="solid", bd=1,
                      bg=PAPER, fg=INK, font=font, padx=12, pady=4).pack(side="left", padx=(0, 8))
        self.reply = tk.Frame(self.page, bg=PAPER)
        self.reply_entry = tk.Entry(self.reply, font=big, width=26, relief="solid", bd=1)
        self.reply_entry.pack(side="left", ipady=4)
        self.reply_entry.bind("<Return>", lambda _event: self.send_reply())
        tk.Button(self.reply, text="Answer", command=self.send_reply, relief="solid", bd=1, bg=PAPER, fg=INK,
                  font=font, padx=10, pady=3).pack(side="left", padx=8)

        self.buttons = tk.Frame(self.page, bg=PAPER)
        self.buttons.pack(fill="x")
        self.main = tk.Button(self.buttons, text="Start", command=self.start, bg=ACCENT, fg="white",
                              activeforeground="white", relief="flat", font=("Segoe UI", 11, "bold"),
                              padx=16, pady=5)
        self.main.pack(side="left")
        self.go = tk.Button(self.buttons, text="Continue", command=self.resume, relief="flat", font=font,
                            padx=12, pady=5, state="disabled")
        self.go.pack(side="left", padx=8)
        tk.Label(self.page, text="Move the mouse or press a key to pause it.", font=("Segoe UI", 9),
                 **{**label, "fg": MUTED}).pack(fill="x", pady=(12, 0))
        self.page.bind("<Configure>", lambda _event: root.after_idle(windows.keep_on_screen, root))
        self.poll()

    @property
    def running(self):
        return self.control is not None

    def list_apps(self):
        self.apps = {PRACTICE: None}
        for target in inspector.open_windows("notepad.exe"):
            self.apps[target.title[:50]] = target
        self.options.delete(0, "end")
        for name in self.apps:
            self.options.add_command(label=name, command=lambda n=name: self.choice.set(n))

    # Buttons

    def start(self):
        if self.running:
            return
        command = self.entry.get().strip()
        if not command:
            self.message.configure(text="Type what it should do first.")
            return
        if not self.agreed and not messagebox.askokcancel("Before it starts", CONSENT, parent=self.root):
            return
        self.agreed = True
        self.control = RunControl()
        self.main.configure(text="Stop  Ctrl+Alt+Q", bg=STOP_RED, command=self.stop)
        self.entry.configure(state="disabled")
        self.menu.configure(state="disabled")
        self.message.configure(text="Starting...")
        self.numbers.configure(text="")
        self.answers = queue.Queue()
        target = self.apps.get(self.choice.get())
        threading.Thread(target=self.work, args=(command, self.choice.get(), target, self.control),
                         daemon=True).start()

    def stop(self):
        if self.control:
            self.control.stop()

    def resume(self):
        if self.control:
            self.control.resume()
            self.message.configure(text="Continuing...")

    def answer(self, value):
        self.answers.put(value)

    def send_reply(self):
        text = self.reply_entry.get().strip()
        if text:
            self.answers.put(text)

    # The task, on its own thread

    def tell(self, kind, *values):
        self.messages.put((kind, *values))

    def wait_for_answer(self, kind, text, otherwise):
        while not self.answers.empty():
            self.answers.get()
        self.tell(kind, text)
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
        return self.wait_for_answer("approve", question_for(action, target, reason), False)

    def ask(self, question):
        window = inspector.foreground()
        answer = self.wait_for_answer("ask", question, "")
        windows.bring_back(window)
        return answer

    def work(self, command, name, target, control):
        cost = ""
        try:
            with Watch(control) as watch:
                window, pid, name = self.open_app(name, target, control)
                windows.bring_back(window)
                driver = Driver(control, watch, {pid}, self.approve,
                                on_target=lambda x, y: self.tell("point", x, y),
                                on_action=lambda a, t: self.tell("say", describe(a, t)))
                limits = Limits()
                agent = Agent(driver, control, name, self.ask, client=self.client, limits=limits,
                              progress=lambda steps, spent: self.tell("numbers", steps, limits.steps, spent),
                              waiting=lambda: self.tell("say", "Paused. Press Continue when you are ready."))
                outcome = agent.run(command)
                cost = f"{outcome.steps} steps. About ${outcome.cost:.2f}."
                heading = {"done": "Done.", "blocked": "Could not finish.", "stopped": "Stopped."}[outcome.status]
                self.tell("end", f"{heading} {outcome.message}", cost)
        except Stopped as reason:
            self.tell("end", f"Stopped. {reason}", cost)
        except (AgentError, Refused, WatchError) as reason:
            self.tell("end", str(reason), cost)
        except Exception as error:  # never leave the window saying it is still running
            self.tell("end", f"Something went wrong: {error}", cost)

    def open_app(self, name, target, control):
        if name == PRACTICE:
            if not self.sheet or self.sheet.process.poll() is not None:
                self.sheet = Sheet()
            if not self.sheet.wait_until(lambda s: "notes" in s["boxes"], control, 10):
                raise Refused("The practice sheet did not open.")
            return self.sheet.state["window"], self.sheet.state["pid"], PRACTICE
        if not target or not windows.exists(target.window):
            raise Refused("That window is closed. Choose an app again.")
        return target.window, target.pid, "Notepad"

    # Updates, on the window's thread

    def poll(self):
        while not self.messages.empty():
            kind, *values = self.messages.get()
            if kind == "say":
                self.message.configure(text=values[0])
            elif kind == "numbers":
                steps, most, spent = values
                self.numbers.configure(text=f"Step {steps} of up to {most}. About ${spent:.2f} so far.")
            elif kind == "point":
                x, y = values
                self.highlight.show((x - 14, y - 14, x + 14, y + 14))
            elif kind in ("approve", "ask"):
                self.asking = True
                self.message.configure(text=values[0])
                if kind == "approve":
                    self.approval.pack(fill="x", pady=(0, 12), before=self.buttons)
                else:
                    self.reply_entry.delete(0, "end")
                    self.reply.pack(fill="x", pady=(0, 12), before=self.buttons)
                    self.reply_entry.focus_force()
            elif kind == "answered":
                self.asking = False
                self.approval.pack_forget()
                self.reply.pack_forget()
                self.message.configure(text="Working...")
            elif kind == "end":
                self.finish(*values)
        paused = bool(self.control and self.control.paused and not self.control.stopped and not self.asking)
        if paused and self.go["state"] == "disabled":
            self.message.configure(text="Paused. Press Continue when you are ready.")
        if self.control and self.control.stopped:
            self.message.configure(text="Stopping...")
        self.go.configure(state="normal" if paused else "disabled")
        self.root.after(40, self.poll)

    def finish(self, message, numbers):
        self.control = None
        self.highlight.clear()
        self.message.configure(text=message)
        self.numbers.configure(text=numbers)
        self.main.configure(text="Start", bg=ACCENT, command=self.start)
        self.entry.configure(state="normal")
        self.menu.configure(state="normal")

    def close(self):
        self.stop()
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
            page.page.pack(fill="both")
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
    page.mode, page.switch = mode, switch
    return page

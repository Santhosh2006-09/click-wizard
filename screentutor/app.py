"""The tutor window and the highlight drawn over the screen."""

import queue
import threading
import tkinter as tk

from PIL import ImageGrab

from . import look, windows
from .tutor import TutorError

KEY_COLOR = "#010203"  # drawn as fully transparent

READY = "Open the app you want to learn, then press Start."


class Highlight(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master, bg=KEY_COLOR)
        self.withdraw()  # until it is set to never take the keyboard
        self.raise_timer = None
        self.overrideredirect(True)
        self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
        self.attributes("-topmost", True, "-transparentcolor", KEY_COLOR)
        self.canvas = tk.Canvas(self, bg=KEY_COLOR, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        windows.make_click_through(self)
        windows.hide_from_screenshots(self)
        self.deiconify()

    def show(self, box):
        self.clear()
        x1, y1, x2, y2 = box
        self.canvas.create_rectangle(x1 - 6, y1 - 6, x2 + 6, y2 + 6, outline=look.HIGHLIGHT, width=5)
        self.stay_in_front()

    def stay_in_front(self):
        """Other always-on-top windows can cover the box at any time."""
        self.attributes("-topmost", True)
        self.lift()
        self.raise_timer = self.after(500, self.stay_in_front)

    def clear(self):
        self.canvas.delete("all")
        if self.raise_timer:
            self.after_cancel(self.raise_timer)
            self.raise_timer = None


class App:
    def __init__(self, root, tutor, goal="", threaded=True):
        self.root, self.tutor, self.threaded = root, tutor, threaded
        self.events = queue.Queue()
        self.history: list[str] = []
        self.goal = ""
        self.run_id = 0  # answers from an older run are dropped
        self.busy = False
        self.other_shortcut = lambda: None
        self.active = True  # false while the other mode is showing

        root.title("Screen Tutor")
        gap = look.px(root, 8)
        root.configure(padx=round(2.25 * gap), pady=2 * gap)
        look.dress(root)
        root.attributes("-topmost", True)
        root.resizable(False, False)
        self.page = tk.Frame(root, bg=look.PAPER)
        self.page.pack(fill="both")
        look.label(self.page, "What do you want to learn?", look.HEADING).pack(fill="x")
        field = look.Field(self.page, "How do I make a pivot table?", width=38)
        self.entry = field.entry
        self.entry.insert(0, goal)
        field.pack(fill="x", pady=(gap, 2 * gap))
        self.entry.bind("<Return>", lambda _event: self.start())
        self.card = look.Panel(self.page, look.PAPER, pad=(0, 0))
        self.card.pack(fill="x", pady=(0, 2 * gap))
        self.message = look.label(self.card, READY, look.LARGE, wraplength=look.px(root, 360))
        self.message.pack(fill="x", padx=0)
        row = tk.Frame(self.page, bg=look.PAPER)
        row.pack(fill="x")
        self.main_button = look.Button(row, "Start", self.advance, "primary")
        self.main_button.pack(side="left")
        self.stop_button = look.Button(row, "Stop", self.stop)
        self.hint = look.label(self.page, "Next step from any app: Ctrl+Alt+N", look.SMALL, look.MUTED)
        self.hint.pack(fill="x", pady=(round(1.5 * gap), 0))
        self.gap = gap

        self.highlight = Highlight(root)
        windows.hide_from_screenshots(root)
        windows.listen_for_hotkey(
            lambda: self.events.put(("hotkey", None, None)),
            lambda: self.events.put(("no hotkey", None, None)),
        )
        root.update_idletasks()
        x = root.winfo_screenwidth() - root.winfo_reqwidth() - 40
        y = root.winfo_screenheight() - root.winfo_reqheight() - 130
        root.geometry(f"+{x}+{y}")
        root.after(50, self.poll)

    @property
    def running(self):
        return bool(self.goal)

    def advance(self):
        if self.running:
            self.ask()
        else:
            self.start()

    def start(self):
        goal = self.entry.get().strip()
        if not goal:
            self.message.configure(text="Type what you want to learn first.")
            return
        self.stop()
        self.goal = goal
        self.stop_button.pack(side="left", padx=self.gap)
        self.ask()

    def ask(self):
        if self.busy:
            return
        self.busy = True
        self.highlight.clear()
        self.message.configure(text="Looking at your screen...")
        self.main_button.configure(state="disabled")
        self.root.update_idletasks()
        run_id, goal, history = self.run_id, self.goal, list(self.history)

        def work():
            try:
                shot = ImageGrab.grab() if self.threaded else None
                result = self.tutor.next_step(goal, history, shot)
            except TutorError as error:
                result = error
            except Exception as error:
                result = TutorError(f"Something went wrong: {error}")
            self.events.put(("answer", run_id, result))

        if self.threaded:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def poll(self):
        while not self.events.empty():
            kind, run_id, result = self.events.get()
            if kind == "hotkey":
                if self.active:
                    self.advance()
                else:
                    self.other_shortcut()
            elif kind == "no hotkey":
                self.hint.configure(text="Ctrl+Alt+N is taken by another program.")
            elif run_id == self.run_id:
                self.show(result)
        self.root.after(50, self.poll)

    def show(self, result):
        self.busy = False
        self.main_button.configure(state="normal")
        if isinstance(result, TutorError):
            self.message.configure(text=str(result))
            self.main_button.configure(text="Try again")
            return
        self.message.configure(text=result.instruction)
        if result.status == "done":
            self.stop(keep_message=True)
            return
        self.main_button.configure(text="I did it" if result.status == "step" else "Look again")
        if result.status == "step":
            self.history.append(result.instruction)
            if result.box:
                self.highlight.show(result.box)

    def stop(self, keep_message=False):
        self.run_id += 1
        self.busy = False
        self.goal = ""
        self.history.clear()
        self.highlight.clear()
        self.main_button.configure(text="Start", state="normal")
        self.stop_button.pack_forget()
        if not keep_message:
            self.message.configure(text=READY)

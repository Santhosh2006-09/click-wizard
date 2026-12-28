"""The small message in the corner. Kept free of slow imports, so it can appear at once."""

import tkinter as tk

from . import windows

TALK_KEYS = "Ctrl+Alt+V"
ACCENT, INK, PAPER = "#e8590c", "#1c1f23", "#ffffff"


class Popup(tk.Toplevel):
    """A small message in the corner. It never takes the keyboard from what the user is doing."""

    def __init__(self, master):
        super().__init__(master, bg=ACCENT)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.timer = None
        self.respond = None  # what to do with the answer
        body = tk.Frame(self, bg=PAPER, padx=16, pady=12)
        body.pack(fill="both", expand=True, padx=(5, 0))
        self.text = tk.Label(body, bg=PAPER, fg=INK, font=("Segoe UI", 11), wraplength=360, justify="left",
                             anchor="w", width=40)
        self.text.pack(fill="x")
        self.text.bind("<Button-1>", lambda _event: None if self.respond else self.hide())
        self.row = tk.Frame(body, bg=PAPER)
        look = {"font": ("Segoe UI", 11), "relief": "solid", "bd": 1, "bg": PAPER, "fg": INK, "padx": 12, "pady": 3}
        self.yes = tk.Button(self.row, command=lambda: self.answer(True), **look)
        self.no = tk.Button(self.row, command=lambda: self.answer(False), **look)
        self.box = tk.Entry(self.row, font=("Segoe UI", 11), relief="solid", bd=1, width=30)
        self.box.bind("<Button-1>", lambda _event: self.type_here())
        self.box.bind("<Return>", lambda _event: self.answer(self.box.get().strip()) if self.box.get().strip() else None)
        self.handle = windows._handle(self)
        windows.never_activate(self)
        windows.hide_from_screenshots(self)

    def type_here(self):
        windows.show(self.handle)
        self.box.focus_force()

    def _place(self, text):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        for part in (self.row, self.yes, self.no, self.box):
            part.pack_forget()
        self.text.configure(text=text if len(text) <= 900 else text[:900] + "... Open the window for the rest.")

    def _appear(self):
        self.update_idletasks()
        left, top, right, bottom = windows.work_area()
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{right - width - 16}+{max(top, bottom - height - 16)}")
        self.deiconify()
        self.lift()

    def notice(self, text, seconds=None):
        self.respond = None
        self._place(text)
        self._appear()
        self.timer = self.after(int(1000 * (seconds or min(20, 4 + len(text) / 15))), self.hide)

    def ask(self, text, respond, yes="Allow once", no="Don't allow"):
        """A yes or no question that waits for a click."""
        self._place(text)
        self.respond = respond
        self.yes.configure(text=yes)
        self.no.configure(text=no)
        self.yes.pack(side="left", padx=(0, 8))
        self.no.pack(side="left")
        self.row.pack(fill="x", pady=(10, 0))
        self._appear()

    def question(self, text, respond):
        """A question answered in words, typed here or spoken."""
        self._place(f"{text}\nHold {TALK_KEYS} to answer, or type here.")
        self.respond = respond
        self.box.delete(0, "end")
        self.box.pack(fill="x", ipady=3)
        self.row.pack(fill="x", pady=(10, 0))
        self._appear()

    def answer(self, value):
        respond = self.respond
        self.hide()
        if respond:
            respond(value)

    def hide(self):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        self.respond = None
        self.withdraw()


def only_one() -> bool:
    """False if Screen Tutor is already running out of sight."""
    only_one.lock = windows.kernel32.CreateMutexW(None, False, "ScreenTutorBackground")
    return windows.ctypes.get_last_error() != 183

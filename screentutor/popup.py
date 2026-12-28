"""The small message in the corner. Kept free of slow imports, so it can appear at once."""

import tkinter as tk

from . import look, windows

TALK_KEYS = "Ctrl+Alt+V"


class Popup(tk.Toplevel):
    """A small message in the corner. It never takes the keyboard from what the user is doing."""

    def __init__(self, master):
        super().__init__(master, bg=look.COLOURS["edge"])
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.timer = None
        self.respond = None  # what to do with the answer
        self.gap = look.px(self, 8)
        body = tk.Frame(self, bg=look.SURFACE, padx=2 * self.gap, pady=round(1.6 * self.gap))
        body.pack(fill="both", expand=True, padx=1, pady=1)
        top = tk.Frame(body, bg=look.SURFACE)
        top.pack(fill="x", pady=(0, self.gap // 2))
        self.dot = look.dot(top, look.COLOURS["danger"])
        self.name = look.label(top, "Screen Tutor", look.SMALL, look.MUTED)
        self.name.pack(side="left")
        self.text = look.label(body, wraplength=look.px(self, 330))
        self.text.pack(fill="x")
        tk.Frame(body, bg=look.SURFACE, width=look.px(self, 330)).pack()  # keeps every message the same width
        self.text.bind("<Button-1>", lambda _event: None if self.respond else self.hide())
        self.row = tk.Frame(body, bg=look.SURFACE)
        self.yes = look.Button(self.row, command=lambda: self.answer(True), kind="primary")
        self.no = look.Button(self.row, command=lambda: self.answer(False))
        self.field = look.Field(self.row, "Your answer", look.NORMAL)
        self.box = self.field.entry
        self.box.bind("<Button-1>", lambda _event: self.type_here())
        self.field.hint.bind("<Button-1>", lambda _event: self.type_here())
        self.box.bind("<Return>", lambda _event: self.answer(self.box.get().strip()) if self.box.get().strip() else None)
        self.handle = windows._handle(self)
        windows.never_activate(self)
        windows.round_corners(self)
        windows.hide_from_screenshots(self)

    def type_here(self):
        windows.show(self.handle)
        self.box.focus_force()

    def _place(self, text):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        for part in (self.dot, self.row, self.yes, self.no, self.field):
            part.pack_forget()
        self.text.configure(text=text if len(text) <= 900 else text[:900] + "... Open the window for the rest.")

    def _appear(self):
        self.update_idletasks()
        left, top, right, bottom = windows.work_area()
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{right - width - 16}+{max(top, bottom - height - 16)}")
        self.deiconify()
        self.lift()

    def notice(self, text, seconds=None, recording=False):
        """A message that goes away by itself. The red dot means the microphone is on."""
        self.respond = None
        self._place(text)
        if recording:
            self.dot.pack(side="left", padx=(0, self.gap // 2), before=self.name)
        self._appear()
        self.timer = self.after(int(1000 * (seconds or min(20, 4 + len(text) / 15))), self.hide)

    def ask(self, text, respond, yes="Allow once", no="Don't allow"):
        """A yes or no question that waits for a click."""
        self._place(text)
        self.respond = respond
        self.yes.configure(text=yes)
        self.no.configure(text=no)
        self.yes.pack(side="left", padx=(0, self.gap))
        self.no.pack(side="left")
        self.row.pack(fill="x", pady=(round(1.4 * self.gap), 0))
        self._appear()

    def question(self, text, respond):
        """A question answered in words, typed here or spoken."""
        self._place(f"{text}\nHold {TALK_KEYS} to answer, or type below.")
        self.respond = respond
        self.box.delete(0, "end")
        self.field.pack(fill="x")
        self.row.pack(fill="x", pady=(round(1.4 * self.gap), 0))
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

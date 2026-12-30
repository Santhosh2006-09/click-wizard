"""Colours, fonts and controls shared by every window. Follows the light or dark setting in Windows.

Orange always means "here": the highlight on the screen, the main button, and anything waiting for the user.
"""

import ctypes
import tkinter as tk
import winreg
from ctypes import wintypes
from functools import lru_cache
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageTk

from .windows import _handle

LIGHT = {"paper": "#f4f5f7", "surface": "#ffffff", "ink": "#1b1d21", "muted": "#5b626b", "edge": "#868e98",
         "soft": "#e4e6ea", "soft_hover": "#d6d9de", "accent": "#c2410c", "accent_hover": "#a33508",
         "on_accent": "#ffffff", "ask": "#ffeee3", "danger": "#b3261e", "danger_hover": "#961d16",
         "on_danger": "#ffffff", "off": "#7b828b", "raised": "#ffffff"}
DARK = {"paper": "#1e2023", "surface": "#2a2d31", "ink": "#f1f2f4", "muted": "#a9b0b9", "edge": "#7d858f",
        "soft": "#363a40", "soft_hover": "#454a51", "accent": "#ff8a4c", "accent_hover": "#ffa473",
        "on_accent": "#1e1206", "ask": "#3d2b20", "danger": "#f2867e", "danger_hover": "#f7a59f",
        "on_danger": "#2b0b08", "off": "#8b929b", "raised": "#565c65"}


def dark_mode() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


IS_DARK = dark_mode()
COLOURS = DARK if IS_DARK else LIGHT
PAPER, SURFACE, INK, MUTED = (COLOURS[name] for name in ("paper", "surface", "ink", "muted"))
HIGHLIGHT = "#e8590c"  # drawn over other apps, so it stays the same in both themes
SMALL, NORMAL, LARGE = ("Segoe UI", 9), ("Segoe UI", 11), ("Segoe UI", 12)
STRONG, HEADING = ("Segoe UI Semibold", 11), ("Segoe UI Semibold", 13)

# kind: fill, fill under the pointer, text
KINDS = {
    "primary": ("accent", "accent_hover", "on_accent"),
    "secondary": ("soft", "soft_hover", "ink"),
    "danger": ("danger", "danger_hover", "on_danger"),
    "quiet": (None, "soft", "ink"),
    "chosen": ("raised", "raised", "ink"),
}


def px(widget, size) -> int:
    """Sizes are written for a normal screen and grow on a sharper one."""
    return round(size * widget.winfo_fpixels("1i") / 96)


@lru_cache(256)
def _shape(width, height, radius, fill, behind, edge="", line=0):
    """A rounded box, drawn large and shrunk so its corners are smooth."""
    image = Image.new("RGB", (width * 4, height * 4), behind)
    ImageDraw.Draw(image).rounded_rectangle((0, 0, width * 4 - 1, height * 4 - 1), radius * 4, fill or behind,
                                            edge or None, line * 4)
    return image.resize((width, height), Image.Resampling.LANCZOS)


def dot(parent, colour) -> tk.Label:
    size = px(parent, 9)
    mark = tk.Label(parent, bd=0, bg=parent["bg"])
    mark.picture = ImageTk.PhotoImage(_shape(size, size, size / 2, colour, parent["bg"]), master=parent)
    mark.configure(image=mark.picture)
    return mark


def pointer(colour, size=32) -> Image.Image:
    """The app's icon: a pointer wearing a wizard's hat, on a round background."""
    image = Image.new("RGBA", (512, 512))
    draw = ImageDraw.Draw(image)
    draw.ellipse((8, 8, 504, 504), fill=colour)
    draw.polygon([(176, 196), (176, 432), (232, 380), (274, 462), (318, 440), (278, 362), (356, 356)], fill="white")
    draw.polygon([(136, 214), (262, 48), (330, 82), (292, 96), (316, 190)], fill="#1f2328")  # hat, tip bent over
    draw.ellipse((96, 176, 362, 238), fill="#1f2328")
    return image.resize((size, size), Image.Resampling.LANCZOS)


def dress(window):
    """Give a window our colours, icon and a title bar that matches the theme."""
    window.configure(bg=PAPER)
    window.app_icon = ImageTk.PhotoImage(pointer(HIGHLIGHT, 64), master=window)
    window.iconphoto(False, window.app_icon)

    def title_bar(event):
        if event.widget is window:  # its outer window exists only once it is shown
            on = ctypes.c_int(IS_DARK)
            ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(wintypes.HWND(_handle(window)), 20, ctypes.byref(on), 4)

    window.bind("<Map>", title_bar, add=True)


def scroll_bar(parent, command) -> tk.Scrollbar:
    bar = tk.Scrollbar(parent, command=command)
    if IS_DARK:
        ctypes.WinDLL("uxtheme").SetWindowTheme(wintypes.HWND(bar.winfo_id()), "DarkMode_Explorer", None)
    return bar


def label(parent, text="", font=NORMAL, colour=INK, **more):
    return tk.Label(parent, text=text, font=font, fg=colour, bg=parent["bg"], anchor="w", justify="left", bd=0,
                    padx=0, **more)


def wrap_to_fit(text):
    """Wrap a label to the space it is given. It asks for no width itself, or it could keep widening the window."""
    text.configure(width=1)
    text.bind("<Configure>", lambda event: text.configure(wraplength=event.width), add=True)


class Button(tk.Button):
    """A normal button, for the keyboard and `invoke` too, with a rounded face."""

    def __init__(self, parent, text="", command=None, kind="secondary", small=False, align="center", **more):
        self.kind, self.small, self.align = kind, small, align
        self.over = self.focused = False
        self.picture = None
        super().__init__(parent, text=text, command=command or "", bd=0, relief="flat", highlightthickness=0,
                         compound="center", bg=parent["bg"], activebackground=parent["bg"], padx=0, pady=0,
                         font=("Segoe UI", 10) if small else STRONG if kind == "primary" else NORMAL,
                         cursor="hand2", **more)
        self.bind("<Enter>", lambda _e: self._mark(over=True))
        self.bind("<Leave>", lambda _e: self._mark(over=False))
        self.bind("<FocusIn>", lambda _e: self._mark(focused=True))
        self.bind("<FocusOut>", lambda _e: self._mark(focused=False))
        self.bind("<Return>", lambda _e: self.invoke())
        self.draw()

    def _mark(self, **marks):
        vars(self).update(marks)
        self.draw()

    def configure(self, cnf=None, **options):
        result = super().configure(cnf, **options)
        if options:
            self.draw()
        return result

    config = configure

    def set_kind(self, kind):
        if kind != self.kind:
            self.kind = kind
            self.draw()

    def draw(self):
        fill, hover, text = KINDS[self.kind]
        off = str(self["state"]) == "disabled"
        colour = COLOURS.get(hover if self.over and not off else fill, "")
        if off and fill:
            colour = COLOURS["soft"]
        face = tkfont.Font(font=self["font"])
        pad, tall = (px(self, 10), px(self, 5)) if self.small else (px(self, 16), px(self, 8))
        width = face.measure(self["text"]) + 2 * pad
        height = face.metrics("linespace") + 2 * tall
        ring = self.focused and not off
        image = _shape(width, height, px(self, 6), colour, self["bg"], INK if ring else "", px(self, 2) if ring else 0)
        self.picture = ImageTk.PhotoImage(image, master=self)
        super().configure(image=self.picture, width=width, height=height, fg=COLOURS[text],
                          activeforeground=COLOURS[text], disabledforeground=COLOURS["off"])


class Panel(tk.Frame):
    """A rounded box that holds other controls."""

    def __init__(self, parent, fill=SURFACE, edge="", pad=(12, 10)):
        super().__init__(parent, bg=fill, padx=px(parent, pad[0]), pady=px(parent, pad[1]))
        self.fill, self.edge, self.behind, self.line = fill, edge, parent["bg"], 1
        # The picture fills the whole frame, so it has to ignore the frame's own padding.
        self.face = tk.Label(self, bd=0, bg=self.behind)
        self.face.place(x=-px(parent, pad[0]), y=-px(parent, pad[1]), relwidth=1, relheight=1,
                        width=2 * px(parent, pad[0]), height=2 * px(parent, pad[1]))
        self.bind("<Configure>", lambda _event: self.draw())

    def paint(self, fill, edge=""):
        """Change the colour of the box and everything in it."""
        self.fill, self.edge = fill, edge
        self.configure(bg=fill)

        def visit(widget):
            for child in widget.winfo_children():
                if child is not self.face:
                    child.configure(bg=fill)
                    if isinstance(child, Button):
                        child.configure(activebackground=fill)
                    visit(child)

        visit(self)
        self.draw()

    def draw(self):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 2 or height < 2:
            return
        image = _shape(width, height, px(self, 8), self.fill, self.behind, self.edge, px(self, self.line) if self.edge else 0)
        self.picture = ImageTk.PhotoImage(image, master=self)
        self.face.configure(image=self.picture)
        self.face.lower()


class Field(Panel):
    """A text box with a hint that disappears when typing starts. Use `entry` for the text."""

    def __init__(self, parent, hint="", font=LARGE, **more):
        super().__init__(parent, SURFACE, COLOURS["edge"], (11, 7))
        self.entry = tk.Entry(self, font=font, relief="flat", bd=0, bg=SURFACE, fg=INK, insertbackground=INK,
                              selectbackground=COLOURS["accent"], selectforeground=COLOURS["on_accent"],
                              highlightthickness=0, **more)
        self.entry.pack(fill="x", expand=True)
        self.hint = label(self, hint, font, MUTED, cursor="xterm")
        self.hint.bind("<Button-1>", lambda _event: self.entry.focus_set())
        self.bind("<Button-1>", lambda _event: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda _event: self._focus(True), add=True)
        self.entry.bind("<FocusOut>", lambda _event: self._focus(False), add=True)
        self.words = more.get("textvariable") or tk.StringVar(self)
        self.entry.configure(textvariable=self.words)
        self.words.trace_add("write", lambda *_: self._hint())
        self._hint()

    def _focus(self, on):
        self.edge, self.line = (COLOURS["accent"], 2) if on else (COLOURS["edge"], 1)
        self.draw()

    def ask(self, hint):
        """Change the hint."""
        if self.hint["text"] != hint:
            self.hint.configure(text=hint)
            self._hint()

    def _hint(self):
        if self.entry.get() or not self.hint["text"]:
            self.hint.place_forget()
        else:
            self.hint.place(in_=self.entry, x=px(self, 2), rely=0.5, anchor="w")


class Tabs(Panel):
    """Two or more choices side by side, with the current one raised."""

    def __init__(self, parent, variable, choices, command):
        super().__init__(parent, COLOURS["soft"], pad=(3, 3))
        self.variable, self.buttons = variable, {}
        for text, value in choices:
            button = Button(self, text, lambda v=value: (variable.set(v), command()), "quiet", small=True)
            button.pack(side="left")
            self.buttons[value] = button
        variable.trace_add("write", lambda *_: self.show())
        self.show()

    def show(self):
        for value, button in self.buttons.items():
            button.set_kind("chosen" if value == self.variable.get() else "quiet")


class Tick(tk.Checkbutton):
    """A check box that is drawn sharply at any screen scaling."""

    def __init__(self, parent, text, variable):
        size = px(parent, 18)
        off = _shape(size, size, px(parent, 4), SURFACE, parent["bg"], COLOURS["edge"], px(parent, 1))
        on = _shape(size * 4, size * 4, px(parent, 4) * 4, COLOURS["accent"], parent["bg"]).copy()
        ImageDraw.Draw(on).line([(size * 0.95, size * 2.1), (size * 1.75, size * 2.9), (size * 3.1, size * 1.2)],
                                COLOURS["on_accent"], size // 2, "curve")
        on = on.resize((size, size), Image.Resampling.LANCZOS)
        self.pictures = [ImageTk.PhotoImage(image, master=parent) for image in (off, on)]
        super().__init__(parent, text="  " + text, variable=variable, image=self.pictures[0],
                         selectimage=self.pictures[1], indicatoron=False, compound="left", bd=0, relief="flat",
                         offrelief="flat", bg=parent["bg"], activebackground=parent["bg"], selectcolor=parent["bg"],
                         fg=INK, activeforeground=INK, font=NORMAL, highlightthickness=px(parent, 1),
                         highlightbackground=parent["bg"], highlightcolor=INK, cursor="hand2", anchor="w")


def menu(parent, **more) -> tk.Menu:
    return tk.Menu(parent, tearoff=False, bg=SURFACE, fg=INK, activebackground=COLOURS["soft_hover"],
                   activeforeground=INK, disabledforeground=COLOURS["off"], font=("Segoe UI", 10), bd=0, **more)


def menu_button(parent, text, items, **more) -> Button:
    """A button that opens a menu under itself. `items` is that menu."""
    button = Button(parent, small=True, **more)

    def say(words):
        button.configure(text=f"{words}  \u25be")

    def drop():
        items.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height() + px(button, 2))

    button.say = say
    say(text)
    button.configure(command=drop)
    return button


def ask_text(title, prompt, parent):
    """Ask for one line of text. None if the user cancels."""
    window = tk.Toplevel(parent, padx=px(parent, 20), pady=px(parent, 18))
    window.title(title)
    dress(window)
    window.transient(parent)
    window.attributes("-topmost", True)
    window.resizable(False, False)
    answer = []

    def done(_event=None):
        answer.append(field.entry.get())
        window.destroy()

    label(window, prompt, wraplength=px(parent, 340)).pack(fill="x")
    field = Field(window, width=36)
    field.pack(fill="x", pady=px(parent, 12))
    row = tk.Frame(window, bg=PAPER)
    row.pack(fill="x")
    Button(row, "OK", done, "primary").pack(side="right")
    Button(row, "Cancel", window.destroy).pack(side="right", padx=px(parent, 8))
    field.entry.bind("<Return>", done)
    window.bind("<Escape>", lambda _event: window.destroy())
    window.geometry(f"+{max(0, parent.winfo_rootx() + px(parent, 20))}+{max(0, parent.winfo_rooty() + px(parent, 60))}")
    window.grab_set()
    field.entry.focus_force()
    window.wait_window()
    return answer[0] if answer else None

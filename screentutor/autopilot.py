"""A scripted task in the practice sheet, to show the controls without any AI."""

import json
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk

from . import windows
from .control import Paused, RunControl, Stopped
from .driver import Driver, Refused
from .watch import Watch, WatchError

NOTE = "South sold the most: 435"
STEPS = [
    ("Selecting the sales table", "table", lambda s: "select" in s["done"]),
    ("Opening the Insert tab", "insert", lambda s: "insert" in s["done"]),
    ("Making the pivot table", "pivot", lambda s: "pivot" in s["done"]),
    ("Clicking the notes box", "notes", None),
    ("Writing a note", None, lambda s: s["notes"] == NOTE),
]


class Sheet:
    """The practice sheet in its own process."""

    def __init__(self):
        self.state = None
        self.process = subprocess.Popen([sys.executable, "-m", "screentutor.practice"],
                                        stdout=subprocess.PIPE, text=True, encoding="utf-8")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.state = json.loads(line)

    def wait_until(self, test, control, seconds=3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            control.check()
            if self.state and test(self.state):
                return True
            control.sleep(0.05)
        return False

    def close(self):
        self.process.terminate()


def run_task(sheet, control, driver, say):
    for text, box, done in STEPS:
        for _attempt in range(5):
            try:
                say(text)
                if box:
                    x1, y1, x2, y2 = sheet.state["boxes"][box]
                    point = ((x1 + x2) / 2 * driver.size[0] / driver.screen[0],
                             (y1 + y2) / 2 * driver.size[1] / driver.screen[1])
                    driver.click(point)
                else:
                    driver.key("ctrl+a")
                    driver.type(NOTE)
                if done is None or sheet.wait_until(done, control):
                    control.sleep(0.4)
                    break
            except Paused:
                say("Paused. Press Continue when you are ready.")
                control.wait_for_continue()
        else:
            raise Refused(f"This step did not work: {text}")


class Panel:
    def __init__(self, root):
        self.root, self.control, self.messages = root, RunControl(), queue.Queue()
        root.title("Screen Tutor practice run")
        root.configure(bg="#ffffff", padx=18, pady=16)
        root.attributes("-topmost", True)
        root.resizable(False, False)
        self.label = tk.Label(root, text="Starting...", bg="#ffffff", fg="#1c1f23", anchor="w",
                              justify="left", wraplength=360, width=40, font=("Segoe UI", 12))
        self.label.pack(fill="x", pady=(0, 12))
        row = tk.Frame(root, bg="#ffffff")
        row.pack(fill="x")
        font = ("Segoe UI", 11)
        self.stop = tk.Button(row, text="Stop  Ctrl+Alt+Q", command=self.control.stop, bg="#b3261e",
                              fg="white", relief="flat", padx=14, pady=5, font=font)
        self.stop.pack(side="left")
        self.go = tk.Button(row, text="Continue", command=self.control.resume, relief="flat",
                            padx=14, pady=5, font=font, state="disabled")
        self.go.pack(side="left", padx=8)
        windows.hide_from_screenshots(root)
        root.update_idletasks()
        root.geometry(f"+{root.winfo_screenwidth() - root.winfo_reqwidth() - 40}+80")
        threading.Thread(target=self.work, daemon=True).start()
        self.poll()

    def work(self):
        say, sheet = self.messages.put, Sheet()
        try:
            with Watch(self.control) as watch:
                if not sheet.wait_until(lambda s: "notes" in s["boxes"], self.control, 10):
                    raise Refused("The practice sheet did not open.")
                # The notes box cannot tell Windows what it is, so it needs a yes.
                # Saying yes to everything is fine only because this sheet is ours.
                driver = Driver(self.control, watch, {sheet.state["pid"]},
                                approve=lambda *_: True)
                run_task(sheet, self.control, driver, say)
                say("Done. It made the pivot table and wrote a note.")
        except Stopped as reason:
            say(f"Stopped. {reason}")
        except (Refused, WatchError) as reason:
            say(f"Could not finish. {reason}")
        finally:
            self.messages.put(None)
            self.sheet = sheet

    def poll(self):
        while not self.messages.empty():
            text = self.messages.get()
            if text is None:
                self.stop.configure(text="Close", command=self.close, bg="#5c636b")
                self.go.pack_forget()
            else:
                self.label.configure(text=text)
        self.go.configure(state="normal" if self.control.paused else "disabled")
        self.root.after(50, self.poll)

    def close(self):
        self.sheet.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    panel = Panel(root)

    def quit_all():
        panel.control.stop()
        root.after(300, lambda: panel.close() if hasattr(panel, "sheet") else root.destroy())

    root.protocol("WM_DELETE_WINDOW", quit_all)
    root.mainloop()

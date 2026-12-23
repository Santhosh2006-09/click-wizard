"""A small fake spreadsheet, so the tutor can be tried without an API key."""

import json
import os
import tkinter as tk

from . import windows
from .tutor import Step

GOAL = "How do I make a pivot table?"
ROWS = [("Region", "Item", "Sales"), ("North", "Pens", "120"), ("South", "Books", "340"),
        ("North", "Books", "210"), ("South", "Pens", "95")]


class PracticeSheet(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master, bg="#ffffff")
        self.title("Practice sheet")
        self.geometry("760x640+80+80")
        self.done: set[str] = set()

        tabs = tk.Frame(self, bg="#1f6f4a")
        tabs.pack(fill="x")
        self.insert_tab = None
        for name in ("Home", "Insert", "Data"):
            button = tk.Button(tabs, text=name, relief="flat", bg="#1f6f4a", fg="white",
                               padx=14, pady=5, command=lambda n=name: self.open_tab(n))
            button.pack(side="left")
            if name == "Insert":
                self.insert_tab = button
        self.ribbon = tk.Frame(self, bg="#eef3f0", height=64)
        self.ribbon.pack(fill="x")
        self.ribbon.pack_propagate(False)
        self.pivot = tk.Button(self.ribbon, text="PivotTable", padx=12,
                               command=lambda: self.finish("pivot"))

        self.table = tk.Frame(self, bg="#c9d3cd")
        self.table.pack(anchor="nw", padx=24, pady=24)
        self.cells = []
        for r, row in enumerate(ROWS):
            for c, value in enumerate(row):
                cell = tk.Label(self.table, text=value, width=12, pady=4, bg="white",
                                fg="#17231d", font=("Segoe UI", 10, "bold" if r == 0 else "normal"))
                cell.grid(row=r, column=c, padx=1, pady=1, sticky="nsew")
                cell.bind("<Button-1>", lambda _event: self.finish("select"))
                self.cells.append(cell)
        self.result = tk.Label(self, bg="white", fg="#17231d", justify="left",
                               font=("Consolas", 11))
        self.result.pack(anchor="nw", padx=24)
        tk.Label(self, text="Notes", bg="white", fg="#17231d", font=("Segoe UI", 10)).pack(
            anchor="nw", padx=24, pady=(12, 2))
        self.notes = tk.Entry(self, width=48, font=("Segoe UI", 11), relief="solid", bd=1)
        self.notes.pack(anchor="nw", padx=24)

        # tkinter does not tell Windows what its controls are called.
        self.update_idletasks()
        for widget in (*tabs.winfo_children(), self.pivot, *self.cells):
            windows.set_name(widget, widget["text"])

    def open_tab(self, name):
        if name == "Insert":
            self.pivot.pack(side="left", padx=12, pady=12)
            self.finish("insert")
        else:
            self.pivot.pack_forget()
            self.done.discard("insert")

    def finish(self, action):
        self.done.add(action)
        if action == "select":
            for cell in self.cells:
                cell.configure(bg="#d9eee3")
        if action == "pivot":
            self.result.configure(text="Region   Total sales\nNorth            330\nSouth            435")


def box_of(widget):
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    return x, y, x + widget.winfo_width(), y + widget.winfo_height()


class DemoTutor:
    """Follows the practice sheet with a scripted lesson. Runs on the UI thread."""

    def __init__(self, sheet: PracticeSheet):
        self.sheet = sheet

    def next_step(self, goal, history, screenshot=None) -> Step:
        sheet = self.sheet
        lesson = [
            ("select", sheet.table, "Click any cell in the table, so the app knows which data to summarize."),
            ("insert", sheet.insert_tab, "Open the Insert tab. New objects such as charts and tables live here."),
            ("pivot", sheet.pivot, "Click PivotTable to group the rows and add up the sales."),
        ]
        if "pivot" in sheet.done:
            return Step("done", "You made a pivot table: it shows total sales for each region.")
        for action, widget, text in lesson:
            if action not in sheet.done:
                if history and history[-1].endswith(text):
                    text = "Not quite yet. " + text
                return Step("step", text, box_of(widget))
        raise AssertionError("unreachable")


def main():
    """Run the sheet by itself and print where its controls are after each change."""
    windows.use_real_pixels()
    root = tk.Tk()
    root.withdraw()
    sheet = PracticeSheet(root)
    sheet.protocol("WM_DELETE_WINDOW", root.destroy)
    sheet.attributes("-topmost", True)
    last = None

    def report():
        nonlocal last
        shown = {"table": sheet.cells[4], "insert": sheet.insert_tab, "pivot": sheet.pivot,
                 "notes": sheet.notes}
        state = {"pid": os.getpid(), "window": windows._handle(sheet), "done": sorted(sheet.done), "notes": sheet.notes.get(),
                 "boxes": {k: box_of(w) for k, w in shown.items() if w.winfo_viewable()}}
        if state != last:
            last = state
            print(json.dumps(state), flush=True)
        root.after(50, report)

    root.after(300, report)
    root.mainloop()


if __name__ == "__main__":
    main()

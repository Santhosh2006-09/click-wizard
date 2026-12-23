"""A throwaway window that prints every input it receives. Used by test_live.py."""

import ctypes
import json
import os
import sys
import tkinter as tk

from screentutor import windows

windows.use_real_pixels()
root = tk.Tk()
root.title(sys.argv[1])
root.geometry(f"420x380+{sys.argv[2]}+120")
root.attributes("-topmost", True)


def tell(*what):
    print(json.dumps(what), flush=True)


pad = tk.Canvas(root, width=400, height=200, bg="white")
pad.pack()
windows.set_name(pad, "Drawing pad")
for event, name in (("<Button-1>", "down"), ("<ButtonRelease-1>", "up"), ("<Button-3>", "right"),
                    ("<Double-Button-1>", "double")):
    pad.bind(event, lambda e, n=name: tell(n, e.x_root, e.y_root))
root.bind("<MouseWheel>", lambda e: tell("wheel", e.delta))
entry = tk.Frame(root, width=300, height=30)  # holds a standard Windows text box
entry.pack(pady=8)
delete = tk.Button(root, text="Delete", command=lambda: tell("deleted"))
delete.pack()
windows.set_name(delete, "Delete")
frame = tk.Frame(root, width=300, height=30)
frame.pack(pady=8)
root.update()
create = ctypes.windll.user32.CreateWindowExW
create.restype = ctypes.c_void_p
create.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong] + [ctypes.c_int] * 4 + [ctypes.c_void_p] * 4
create(0, "EDIT", "", 0x50800020, 0, 0, 300, 28, frame.winfo_id(), None, None, None)  # password style
box = create(0, "EDIT", "", 0x50800080, 0, 0, 300, 28, entry.winfo_id(), None, None, None)
shown = ""


def watch_text():
    global shown
    text = ctypes.create_unicode_buffer(500)
    ctypes.windll.user32.SendMessageW(ctypes.c_void_p(box), 0x000D, 500, text)
    if text.value != shown:
        shown = text.value
        tell("text", shown)
    root.after(20, watch_text)


watch_text()


def middle(widget):
    return (widget.winfo_rootx() + widget.winfo_width() // 2, widget.winfo_rooty() + widget.winfo_height() // 2)


root.after(400, lambda: tell("ready", os.getpid(), {
    "pad": middle(pad), "entry": middle(entry), "delete": middle(delete), "password": middle(frame)}))
root.mainloop()

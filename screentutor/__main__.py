import argparse
import sys
import tkinter as tk


def main():
    parser = argparse.ArgumentParser(prog="screen-tutor", description="Shows you where to click, one step at a time.")
    parser.add_argument("--demo", action="store_true",
                        help="try a scripted lesson; no API key, nothing leaves your PC")
    parser.add_argument("--practice-run", action="store_true",
                        help="watch a scripted task use your mouse in a practice sheet; no AI")
    parser.add_argument("--background", action="store_true",
                        help="run out of sight; hold Ctrl+Alt+V to speak a command")
    args = parser.parse_args()
    if sys.platform != "win32":
        sys.exit("Screen Tutor only runs on Windows.")

    from . import windows

    windows.use_real_pixels()
    if args.practice_run:
        from . import autopilot

        autopilot.main()
        return
    if args.background:
        from tkinter import messagebox

        from .popup import Popup, only_one

        if not only_one():
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo("Screen Tutor", "It is already running. Look for its icon near the clock.")
            return
    if args.background:
        with windows.keep_front():
            root = tk.Tk()
            root.withdraw()  # before anything is drawn, so nothing flashes up
            popup = Popup(root)
            popup.notice("Screen Tutor is starting. The first time can take half a minute.", 60)
            root.update()
    else:
        root = tk.Tk()
    from .app import App  # slow to load
    if args.demo:
        from .practice import GOAL, DemoTutor, PracticeSheet

        App(root, DemoTutor(PracticeSheet(root)), goal=GOAL, threaded=False)
    else:
        from .tutor import AITutor

        from .doer import add_do_it_mode

        if args.background:
            from .quiet import Quiet

            with windows.keep_front():
                tutor_app = App(root, AITutor())
                Quiet(root, add_do_it_mode(root, tutor_app), tutor_app, popup=popup)
        else:
            add_do_it_mode(root, App(root, AITutor()))
    root.mainloop()


def background():
    """Starts without a console window."""
    sys.argv[1:] = ["--background"]
    main()


if __name__ == "__main__":
    main()

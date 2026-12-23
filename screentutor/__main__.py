import argparse
import sys
import tkinter as tk


def main():
    parser = argparse.ArgumentParser(prog="screen-tutor", description="Shows you where to click, one step at a time.")
    parser.add_argument("--demo", action="store_true",
                        help="try a scripted lesson; no API key, nothing leaves your PC")
    parser.add_argument("--practice-run", action="store_true",
                        help="watch a scripted task use your mouse in a practice sheet; no AI")
    args = parser.parse_args()
    if sys.platform != "win32":
        sys.exit("Screen Tutor only runs on Windows.")

    from . import windows
    from .app import App

    windows.use_real_pixels()
    if args.practice_run:
        from . import autopilot

        autopilot.main()
        return
    root = tk.Tk()
    if args.demo:
        from .practice import GOAL, DemoTutor, PracticeSheet

        App(root, DemoTutor(PracticeSheet(root)), goal=GOAL, threaded=False)
    else:
        from .tutor import AITutor

        from .doer import add_do_it_mode

        add_do_it_mode(root, App(root, AITutor()))
    root.mainloop()


if __name__ == "__main__":
    main()

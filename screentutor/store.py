"""Settings, saved tasks and the activity log, kept in one folder on this PC."""

import json
import os
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

MAX_LOG = 1_000_000  # bytes; the older half is dropped after this


def home() -> Path:
    base = os.environ.get("SCREEN_TUTOR_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ScreenTutor"
    return Path(base)


@dataclass
class Settings:
    steps: int = 40
    dollars: float = 1.0
    model: str = ""  # empty means the default
    tasks: dict = field(default_factory=dict)  # name -> command

    @classmethod
    def load(cls):
        try:
            data = json.loads((home() / "settings.json").read_text("utf-8"))
            known = {f.name: data[f.name] for f in fields(cls) if f.name in data}
            loaded = cls(**known)
            loaded.set_limits(loaded.steps, loaded.dollars)
            loaded.tasks = {str(k): str(v) for k, v in dict(loaded.tasks).items()}
            loaded.model = str(loaded.model)
            return loaded
        except (OSError, ValueError, TypeError, AttributeError):
            return cls()  # missing or damaged: start again with safe limits

    def set_limits(self, steps, dollars):
        steps, dollars = int(steps), float(dollars)
        if not 1 <= steps <= 200:
            raise ValueError("Steps must be from 1 to 200.")
        if not 0.05 <= dollars <= 20:
            raise ValueError("The spending limit must be from $0.05 to $20.")
        self.steps, self.dollars = steps, dollars

    def save(self):
        home().mkdir(parents=True, exist_ok=True)
        new = home() / "settings.new"
        new.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), "utf-8")
        new.replace(home() / "settings.json")


class Log:
    """What was done and allowed. Never holds screenshots, commands or typed text."""

    def __init__(self):
        self.path = home() / "activity.log"

    def add(self, text):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > MAX_LOG:
                lines = self.path.read_text("utf-8").splitlines(True)
                self.path.write_text("".join(lines[len(lines) // 2:]), "utf-8")
            with open(self.path, "a", encoding="utf-8") as out:
                out.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {' '.join(text.split())}\n")
        except OSError:
            pass  # a full disk should not end the task

    def clear(self):
        self.path.unlink(missing_ok=True)

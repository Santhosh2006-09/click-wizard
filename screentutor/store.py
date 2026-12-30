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
    month_dollars: float = 20.0
    careful: bool = False  # ask before every action
    read_aloud: bool = False
    listen: bool = False  # wait for the app's name, with the microphone always on
    background_ok: bool = False  # agreed to what background commands send
    blocked: list = field(default_factory=list)  # app names
    later: list = field(default_factory=list)  # [when, command], with when as an ISO time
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
            loaded.set_month(loaded.month_dollars)
            loaded.listen = loaded.listen is True
            loaded.background_ok = loaded.background_ok is True
            loaded.careful, loaded.read_aloud = bool(loaded.careful), bool(loaded.read_aloud)
            loaded.blocked = [str(name) for name in list(loaded.blocked)]
            loaded.later = [[datetime.fromisoformat(when).isoformat(), str(what)] for when, what in loaded.later]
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

    def set_month(self, dollars):
        dollars = float(dollars)
        if not 0 <= dollars <= 1000:
            raise ValueError("The monthly limit must be from $0 to $1000.")
        self.month_dollars = dollars

    def save(self):
        home().mkdir(parents=True, exist_ok=True)
        new = home() / "settings.new"
        new.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), "utf-8")
        new.replace(home() / "settings.json")


class Spending:
    """Dollars spent each month, by this PC's own count."""

    def __init__(self):
        self.path = home() / "spending.json"

    def _months(self):
        try:
            return {str(k): float(v) for k, v in json.loads(self.path.read_text("utf-8")).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def this_month(self) -> float:
        return self._months().get(f"{datetime.now():%Y-%m}", 0.0)

    def add(self, dollars):
        months = self._months()
        month = f"{datetime.now():%Y-%m}"
        months[month] = months.get(month, 0.0) + dollars
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps(months, indent=2), "utf-8")
        new.replace(self.path)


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

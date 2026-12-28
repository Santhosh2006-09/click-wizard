"""File work inside one folder the user chose. Nothing is ever deleted for good."""

import ctypes
import os
import re
import time
import uuid
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from . import office
from .documents import KINDS, read_document
from .driver import Refused

MAX_LISTED = 500
MAX_READ = 20_000
MAX_BYTES = 5_000_000
MAX_MOVES = 200
MAX_DOCUMENT = 50_000_000
MAX_SEARCHED, MAX_FOUND, SEARCH_SECONDS = 5000, 50, 20
# Files that run when opened, so creating or renaming one could start something later.
RUNNABLE = {".exe", ".com", ".scr", ".msi", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
            ".wsf", ".wsh", ".hta", ".reg", ".lnk", ".url", ".cpl", ".dll", ".jar", ".pif", ".inf",
            ".py", ".pyw", ".application", ".appref-ms", ".msc", ".sct", ".library-ms", ".settingcontent-ms"}
PRIVATE = re.compile(r"^\.env|^id_(rsa|dsa|ecdsa|ed25519)|\.(pem|key|pfx|p12|kdbx|ppk)$|"
                     r"^\.(ssh|aws|gnupg)$|credential|password|secret", re.IGNORECASE)
BAD_NAME = re.compile(r'[<>:"|?*\x00-\x1f]|[. ]$|^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', re.IGNORECASE)


KNOWN = {"desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
         "downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "music": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
         "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}", "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"}


def known_folder(name) -> str:
    """Where Windows keeps Documents and similar folders, which may be inside OneDrive."""
    path = ctypes.c_wchar_p()
    wanted = uuid.UUID(KNOWN[name]).bytes_le
    if ctypes.windll.shell32.SHGetKnownFolderPath(wanted, 0, None, ctypes.byref(path)) or not path.value:
        raise Refused(f"Windows has no {name} folder.")
    return path.value


def check_folder(path) -> Path:
    """The folder to work in, or Refused if giving access to it would be too broad."""
    folder = Path(path).resolve()
    if not folder.is_dir():
        raise Refused("That folder does not exist.")
    system = [Path(os.environ[v]).resolve() for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)",
                                                      "ProgramData", "APPDATA", "LOCALAPPDATA") if v in os.environ]
    home = Path.home().resolve()
    if folder == folder.parent or folder == home or folder in home.parents:
        raise Refused("That covers too much. Choose a folder inside it, such as Documents.")
    if any(folder == s or s in folder.parents for s in system[:4]) or folder in system[4:]:
        raise Refused("That is a system folder. Choose one of your own.")
    if ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) != 3:
        raise Refused("Choose a folder on this PC. Other drives may have no Recycle Bin.")
    return folder


class _FileOperation(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", wintypes.WORD), ("aborted", wintypes.BOOL),
                ("mappings", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]


def to_recycle_bin(paths):
    # Delete, but only to the Recycle Bin: undo on, no messages, and warn instead of deleting for good.
    job = _FileOperation(None, 3, "\0".join(map(str, paths)) + "\0", None, 0x0040 | 0x0010 | 0x0004 | 0x4000)
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(job)) or job.aborted:
        raise Refused("Windows could not move that to the Recycle Bin.")


class Files:
    def __init__(self, approve, done=None, check=None):
        self.check = check or (lambda: None)  # raises when the user has pressed Stop
        self.root = None
        self.approve = approve  # question -> bool
        self.done = done or (lambda _text: None)  # told about every change
        # Newest last: ("moved", old, new), ("folder", path), ("file", path) or ("edited", before, after, path)
        self.changes = []
        self.offered = set()  # folders the user has allowed in this conversation
        self.editing = set()  # files the user has allowed changes to

    def choose(self, path):
        self.root = check_folder(path)
        self.offered.add(self.root)

    def use_folder(self, folder) -> str:
        """Work in another folder, once the user has said yes to it."""
        first, *rest = Path(folder.strip().replace("/", "\\")).parts or [""]
        if first.lower() in KNOWN:
            folder = str(Path(known_folder(first.lower()), *rest))
        if not Path(folder).is_absolute():
            raise Refused("Give a full path, or start with Desktop, Documents, Downloads, Music, Pictures or Videos.")
        root = check_folder(folder)
        if root not in self.offered and not self.approve(
                f"Let it use this folder?\n{root}\nIt can read, move and rename files there."):
            raise Refused("The user did not allow that folder.")
        self.choose(root)
        return self.list_files("")

    def _path(self, text) -> Path:
        if self.root is None:
            raise Refused("No folder is chosen. Call use_folder first.")
        parts = Path(text.replace("/", "\\")).parts
        inner = parts[len(self.root.parts):] if Path(text).is_absolute() else parts
        if any(BAD_NAME.search(p) for p in inner if p not in (".", "..")):
            raise Refused(f"{text} is not a valid name.")
        path = (self.root / text).resolve()  # also follows shortcuts to other folders
        if path != self.root and self.root not in path.parents:
            raise Refused(f"{text} is outside the chosen folder.")
        return path

    def _old(self, text) -> Path:
        path = self._path(text)
        if path == self.root:
            raise Refused("The chosen folder itself cannot be changed.")
        if not path.exists():
            raise Refused(f"There is no {text}.")
        return path

    def _new(self, text, taken_ok=False) -> Path:
        path = self._path(text)
        if path.suffix.lower() in RUNNABLE:
            raise Refused("Making programs, scripts and shortcuts is off limits.")
        if path.exists() and not taken_ok:
            raise Refused(f"{text} already exists.")
        return path

    def _name(self, path):
        return str(path.relative_to(self.root))

    # What the AI can do

    def list_files(self, path) -> str:
        folder = self._path(path or ".")
        if not folder.is_dir():
            raise Refused(f"{path} is not a folder.")
        lines = []
        with os.scandir(folder) as entries:
            for entry in sorted(entries, key=lambda e: (not e.is_dir(), e.name.lower())):
                info = entry.stat(follow_symlinks=False)
                changed = f"{datetime.fromtimestamp(info.st_mtime):%Y-%m-%d %H:%M}"
                lines.append(f"{entry.name}\\" if entry.is_dir() else f"{entry.name} | {info.st_size} bytes | {changed}")
        shown = lines[:MAX_LISTED]
        more = f"\n...and {len(lines) - MAX_LISTED} more, not shown" if len(lines) > MAX_LISTED else ""
        return f"{folder}\n" + ("\n".join(shown) or "(empty)") + more

    def read_file(self, path, start=0) -> str:
        file = self._old(path)
        if any(PRIVATE.search(p) for p in file.relative_to(self.root).parts):
            raise Refused("That looks like a file with passwords or keys, so it stays private.")
        text = self._text(file)
        self.done(f"Read {self._name(file)}")
        end = max(start, 0) + MAX_READ
        more = f"\n...cut here. Continue from {end}; the file has {len(text)} characters" if len(text) > end else ""
        return text[max(start, 0):end] + more

    def _text(self, file) -> str:
        document = file.suffix.lower() in KINDS
        if not file.is_file() or file.stat().st_size > (MAX_DOCUMENT if document else MAX_BYTES):
            raise Refused("That file is too large to read.")
        if document:
            return read_document(file)
        raw = file.read_bytes()
        text = None
        for encoding in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                pass
        if text is None or "\0" in text:
            raise Refused("That is not a text file. Open it in its app instead.")
        return text

    def search_files(self, text, path) -> str:
        """Find words in file names and inside files, with a little of the text around them."""
        folder, wanted = self._path(path or "."), text.lower().strip()
        if not wanted or not folder.is_dir():
            raise Refused("Give some text to look for, and a folder to look in.")
        found, looked, end = [], 0, time.monotonic() + SEARCH_SECONDS
        for place, folders, names in os.walk(folder):
            # Links could lead out of the chosen folder, so they are not followed.
            folders[:] = sorted(f for f in folders if not PRIVATE.search(f) and not os.path.isjunction(
                os.path.join(place, f)) and not os.path.islink(os.path.join(place, f)))
            for name in sorted(names):
                self.check()
                file = Path(place) / name
                if len(found) >= MAX_FOUND or looked >= MAX_SEARCHED or time.monotonic() > end:
                    return "\n".join(found) + "\n...stopped early. Search a smaller folder or other words."
                looked += 1
                if wanted in name.lower():
                    found.append(f"{self._name(file)}: in the name")
                if PRIVATE.search(name) or file.is_symlink():
                    continue
                try:
                    content = self._text(file)
                except (Refused, OSError):
                    continue
                at = content.lower().find(wanted)
                if at >= 0:
                    page = re.findall(r"\[(?:Page|Slide|Sheet) [^\]\n]*\]", content[:at])
                    near = " ".join(content[max(0, at - 60):at + len(wanted) + 60].split())
                    found.append(f"{self._name(file)}{' ' + page[-1] if page else ''}: ...{near}...")
        self.done(f"Searched {looked} files")
        return "\n".join(found) or f"Nothing found in {looked} files."

    def write_file(self, path, text) -> str:
        file = self._new(path, taken_ok=True)
        if file.exists():
            if not file.is_file():
                raise Refused(f"{path} is a folder.")
            if not self.approve(f"Replace {self._name(file)}?\nThe current version goes to the Recycle Bin."):
                raise Refused("The user did not allow it.")
            to_recycle_bin([file])
        self._make_folders(file.parent)
        with open(file, "x", encoding="utf-8", newline="") as out:  # never writes over a file
            out.write(text)
        self.changes.append(("file", file))
        self.done(f"Wrote {self._name(file)}")
        return f"Wrote {self._name(file)}."

    def write_word(self, path, blocks) -> str:
        return self._create(path, ".docx", office.new_word(blocks))

    def edit_word(self, path, replacements, add) -> str:
        if not replacements and not add:
            raise Refused("Say what to change.")
        file = self._editable(path, ".docx")
        raw = file.read_bytes()
        new, count = office.edit_word(raw, file.name, replacements, add)
        self._save(file, raw, new)
        return f"Saved. Replaced text in {count} places and added {len(add)} paragraphs."

    def write_excel(self, path, sheet, cells) -> str:
        if not self._path(path).exists():
            made = self._create(path, ".xlsx", office.edit_excel(b"", path, sheet, cells))
            return made + " Formulas are worked out when it is opened in Excel."
        file = self._editable(path, ".xlsx")
        raw = file.read_bytes()
        self._save(file, raw, office.edit_excel(raw, file.name, sheet, cells))
        return f"Changed {len(cells)} cells. Formulas are worked out when it is opened in Excel."

    def _create(self, path, ending, data) -> str:
        file = self._new(path)
        if file.suffix.lower() != ending:
            raise Refused(f"The name must end in {ending}.")
        self.check()
        self._make_folders(file.parent)
        with open(file, "xb") as out:
            out.write(data)
        self.changes.append(("file", file))
        self.done(f"Made {self._name(file)}")
        return f"Made {self._name(file)}."

    def _editable(self, path, ending) -> Path:
        file = self._old(path)
        if file.suffix.lower() != ending or not file.is_file():
            raise Refused(f"Only {ending} files can be changed this way.")
        if file.stat().st_size > MAX_DOCUMENT:
            raise Refused("That file is too large to change.")
        if PRIVATE.search(file.name):
            raise Refused("That looks like a file with passwords or keys, so it stays private.")
        if file not in self.editing:
            if not self.approve(f"Change {self._name(file)}?\nYou can undo it until you quit."):
                raise Refused("The user did not allow it.")
            self.editing.add(file)
        return file

    def _save(self, file, before, after):
        self.check()
        if file.read_bytes() != before:
            raise Refused("The file was changed by something else just now. Read it again.")
        _replace(file, after)
        self.changes.append(("edited", before, after, file))
        self.done(f"Changed {self._name(file)}")

    def make_folder(self, path) -> str:
        folder = self._new(path)
        self._make_folders(folder)
        return f"Made {self._name(folder)}."

    def _make_folders(self, folder):
        missing = []
        while not folder.exists():
            missing.append(folder)
            folder = folder.parent
        for new in reversed(missing):
            new.mkdir()
            self.changes.append(("folder", new))
            self.done(f"Made folder {self._name(new)}")

    def move_files(self, moves) -> str:
        """Move or rename. Everything is checked first, so a bad list changes nothing."""
        if not 1 <= len(moves) <= MAX_MOVES:
            raise Refused(f"Move 1 to {MAX_MOVES} files at a time.")
        pairs = [(self._old(m["from"]), self._new(m["to"])) for m in moves]
        new_names = [str(new).lower() for _, new in pairs]
        if len(set(new_names)) < len(pairs) or len({old for old, _ in pairs}) < len(pairs):
            raise Refused("Two moves use the same file or the same new name.")
        for old, new in pairs:
            if old in new.parents:
                raise Refused(f"{self._name(old)} cannot go inside itself.")
        moved = 0
        for old, new in pairs:
            self.check()
            try:
                self._make_folders(new.parent)
                os.rename(old, new)  # on Windows this fails instead of replacing a file
            except OSError as error:
                raise Refused(f"{moved} of {len(pairs)} were moved. {self._name(old)} was not: "
                              f"{error.strerror}.") from error
            self.changes.append(("moved", old, new))
            self.done(f"Moved {self._name(old)} to {self._name(new)}")
            moved += 1
        return f"Moved {moved}."

    def recycle_files(self, paths) -> str:
        files = [self._old(p) for p in paths]
        if not files:
            raise Refused("No files were named.")
        names = [self._name(f) for f in files]
        shown = "\n".join(names[:8]) + (f"\n...and {len(names) - 8} more" if len(names) > 8 else "")
        count = "this" if len(names) == 1 else f"these {len(names)} items"
        if not self.approve(f"Move {count} to the Recycle Bin?\n{shown}"):
            raise Refused("The user did not allow it.")
        to_recycle_bin(files)
        for name in names:
            self.done(f"Moved {name} to the Recycle Bin")
        return f"Moved {len(files)} to the Recycle Bin."

    # What the user can do

    def undo(self) -> str:
        """Put moved files back, and take away files and folders that were made."""
        back, stuck = 0, []
        for change in reversed(self.changes):
            kind, path = change[0], change[-1]
            try:
                if kind == "moved":
                    if change[1].exists() or not path.exists():
                        raise Refused("")
                    change[1].parent.mkdir(parents=True, exist_ok=True)
                    os.rename(path, change[1])
                elif kind == "folder":
                    path.rmdir()  # only works when empty
                elif kind == "edited":
                    if path.read_bytes() != change[2]:
                        raise Refused("")  # edited again since, so putting it back would lose that
                    _replace(path, change[1])
                elif path.exists():
                    to_recycle_bin([path])
                back += 1
            except (OSError, Refused):
                stuck.append(path.name)
        self.changes.clear()
        text = f"Undid {back} file change{'' if back == 1 else 's'}."
        return text + (f" Could not undo: {', '.join(stuck[:5])}." if stuck else "")


def _replace(file, data):
    """Swap in new contents in one move, so a crash cannot leave half a file."""
    new = file.with_name(f"~{uuid.uuid4().hex}.tmp")
    try:
        new.write_bytes(data)
        os.replace(new, file)
    except PermissionError as error:
        raise Refused(f"{file.name} is open in another program or read-only. Close it first.") from error
    finally:
        new.unlink(missing_ok=True)


def _tool(name, description, **properties):
    return {"name": name, "description": description, "strict": True,
            "input_schema": {"type": "object", "properties": properties, "required": list(properties),
                             "additionalProperties": False}}


def _list(**properties):
    return {"type": "array", "items": {"type": "object", "properties": properties, "required": list(properties),
                                       "additionalProperties": False}}


TEXT = {"type": "string"}
BLOCKS = _list(style={"type": "string", "enum": list(office.STYLES)}, text=TEXT)
FILE_TOOLS = [
    _tool("use_folder", "Choose the folder to work in, such as Downloads, Documents\\School or a full path, and list "
          "it. The user is asked the first time. The other file tools then work inside it.", folder=TEXT),
    _tool("list_files", "List a folder. Paths are relative to the folder the user chose; use an empty path "
          "for that folder itself.", path=TEXT),
    _tool("read_file", "Read a text, PDF, Word, Excel or PowerPoint file. Use 0 to start at the beginning.",
          path=TEXT, start={"type": "integer"}),
    _tool("search_files", "Find text in file names and inside text, PDF and Office files, including subfolders.",
          text=TEXT, path=TEXT),
    _tool("write_file", "Create a text file, such as .txt, .md or .csv. Replacing a file asks the user first.",
          path=TEXT, text=TEXT),
    _tool("write_word", "Create a Word document (.docx) from paragraphs in order.", path=TEXT, blocks=BLOCKS),
    _tool("edit_word", "Change a Word document. Replaces exact text everywhere it appears, keeping its formatting, "
          "then adds paragraphs at the end. Either list may be empty. Read the file first.",
          path=TEXT, replacements=_list(old=TEXT, new=TEXT), add=BLOCKS),
    _tool("write_excel", "Set cells in an Excel workbook (.xlsx), creating it if it does not exist. Values are text: "
          "numbers become numbers and =SUM(A1:A3) becomes a formula. Use an empty sheet name for the first sheet. "
          "Read an existing file first.", path=TEXT, sheet=TEXT, cells=_list(cell=TEXT, value=TEXT,
                                                                           bold={"type": "boolean"})),
    _tool("make_folder", "Make a folder.", path=TEXT),
    _tool("move_files", "Move or rename files and folders. Never replaces an existing file. Send all of "
          "them in one call.", moves={"type": "array", "items": {
              "type": "object", "properties": {"from": TEXT, "to": TEXT}, "required": ["from", "to"],
              "additionalProperties": False}}),
    _tool("recycle_files", "Move files or folders to the Recycle Bin. Asks the user first.",
          paths={"type": "array", "items": TEXT}),
]

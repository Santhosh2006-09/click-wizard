import subprocess
import sys

import pytest

from screentutor import files
from screentutor.driver import Refused
from screentutor.files import Files

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """A folder with a neighbour that must never be touched. The Recycle Bin is a plain list."""
    root = tmp_path / "chosen"
    root.mkdir()
    (tmp_path / "secret.txt").write_text("outside")
    for name in ("b.txt", "a.txt"):
        (root / name).write_text(name)
    asked, binned = [], []

    def recycle(paths):
        for path in paths:
            binned.append(path.name)
            path.unlink() if path.is_file() else path.rmdir()

    monkeypatch.setattr(files, "to_recycle_bin", recycle)
    work = Files(lambda q: asked.append(q) or work.answer)
    work.answer, work.asked, work.binned = True, asked, binned
    monkeypatch.setattr(files, "check_folder", lambda p: p.resolve())
    work.choose(root)
    return work


@pytest.mark.parametrize("path", ["../secret.txt", "..\\secret.txt", "C:\\Windows\\win.ini", "a/../../secret.txt",
                                  "\\\\server\\share\\x", "C:secret.txt", "\\Windows\\win.ini"])
def test_nothing_outside_the_folder(desk, path):
    for action in (lambda: desk.read_file(path), lambda: desk.write_file(path, "x"),
                   lambda: desk.move_files([{"from": "a.txt", "to": path}]),
                   lambda: desk.recycle_files([path]), lambda: desk.list_files(path)):
        with pytest.raises(Refused):
            action()
    assert (desk.root.parent / "secret.txt").read_text() == "outside" and (desk.root / "a.txt").exists()


def test_a_linked_folder_is_not_a_way_out(desk):
    link = desk.root / "link"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(desk.root.parent)], check=True, capture_output=True)
    with pytest.raises(Refused, match="outside"):
        desk.read_file("link/secret.txt")
    link.rmdir()


@pytest.mark.parametrize("name", ["run.bat", "tool.py", "x.PS1", "a.lnk", "b.exe", "a.txt:hidden", "nul", "bad?.txt", "x.bat."])
def test_programs_and_odd_names_are_refused(desk, name):
    with pytest.raises(Refused):
        desk.write_file(name, "x")
    with pytest.raises(Refused):
        desk.move_files([{"from": "a.txt", "to": name}])


@pytest.mark.parametrize("name", [".env", "id_rsa", "server.key", "my passwords.txt", "Credentials.csv"])
def test_private_files_are_not_read(desk, name):
    (desk.root / name).write_text("hunter2")
    with pytest.raises(Refused, match="private"):
        desk.read_file(name)


def test_move_rename_and_undo(desk):
    desk.move_files([{"from": "a.txt", "to": "Notes/2026/first.txt"}, {"from": "b.txt", "to": "second.txt"}])
    assert (desk.root / "Notes/2026/first.txt").read_text() == "a.txt"
    desk.write_file("new.md", "hi")
    assert desk.undo() == "Undid 5 file changes."
    assert sorted(p.name for p in desk.root.iterdir()) == ["a.txt", "b.txt"] and desk.binned == ["new.md"]


def test_a_bad_list_moves_nothing(desk):
    for moves in ([{"from": "a.txt", "to": "x.txt"}, {"from": "b.txt", "to": "X.txt"}],
                  [{"from": "a.txt", "to": "x.txt"}, {"from": "none.txt", "to": "y.txt"}],
                  [{"from": "a.txt", "to": "b.txt"}]):
        with pytest.raises(Refused):
            desk.move_files(moves)
    assert sorted(p.name for p in desk.root.iterdir()) == ["a.txt", "b.txt"]


def test_undo_keeps_a_file_that_took_the_old_place(desk):
    desk.move_files([{"from": "a.txt", "to": "moved.txt"}])
    (desk.root / "a.txt").write_text("newer")
    assert "Could not undo: moved.txt" in desk.undo()
    assert (desk.root / "a.txt").read_text() == "newer" and (desk.root / "moved.txt").exists()


def test_deleting_and_replacing_need_a_yes(desk):
    desk.answer = False
    with pytest.raises(Refused):
        desk.recycle_files(["a.txt"])
    with pytest.raises(Refused):
        desk.write_file("a.txt", "new")
    assert (desk.root / "a.txt").read_text() == "a.txt" and len(desk.asked) == 2 and "a.txt" in desk.asked[0]
    desk.answer = True
    desk.write_file("a.txt", "new")
    desk.recycle_files(["b.txt"])
    assert desk.binned == ["a.txt", "b.txt"] and (desk.root / "a.txt").read_text() == "new"


def test_reading_kinds_of_text(desk):
    (desk.root / "u16.txt").write_text("caf\u00e9", "utf-16")
    (desk.root / "old.txt").write_bytes("caf\u00e9".encode("cp1252"))
    (desk.root / "photo.png").write_bytes(b"\x89PNG\0\0")
    (desk.root / "long.txt").write_text("x" * 30_000)
    assert desk.read_file("u16.txt") == desk.read_file("old.txt") == "caf\u00e9"
    assert "30000 characters" in desk.read_file("long.txt") and len(desk.read_file("long.txt", 20_000)) == 10_000
    with pytest.raises(Refused, match="not a text file"):
        desk.read_file("photo.png")


def test_listing(desk):
    (desk.root / "Zed").mkdir()
    lines = desk.list_files("").splitlines()[1:]
    assert [line.split(" |")[0] for line in lines] == ["Zed\\", "a.txt", "b.txt"]


def test_no_folder_chosen():
    with pytest.raises(Refused, match="No folder"):
        Files(None).list_files("")


@pytest.mark.parametrize("path", ["C:\\", "C:\\Windows\\System32", "C:\\Users", "~"])
def test_folders_that_are_too_broad(path):
    from pathlib import Path

    with pytest.raises(Refused):
        files.check_folder(Path(path).expanduser())

"""Copying the packaged app into place, in temporary folders."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")

if sys.platform == "win32":
    from screentutor import install


def program(folder, text):
    folder.mkdir()
    (folder / install.PROGRAM).write_text(text)
    return folder


def test_a_new_version_replaces_the_old_one(tmp_path):
    new, target = program(tmp_path / "new", "2"), program(tmp_path / "app", "1")
    (target / "left-over.dll").write_text("old")
    install.copy_program(new, target)
    assert [p.name for p in target.iterdir()] == [install.PROGRAM] and (target / install.PROGRAM).read_text() == "2"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["app", "new"]


def test_a_folder_that_is_not_the_app_is_left_alone(tmp_path):
    new, target = program(tmp_path / "new", "2"), tmp_path / "app"
    target.mkdir()
    (target / "essay.docx").write_text("mine")
    with pytest.raises(OSError, match="left alone"):
        install.copy_program(new, target)
    assert (target / "essay.docx").read_text() == "mine"


def test_only_the_app_is_copied_when_unpacked_among_other_files(tmp_path):
    new = program(tmp_path / "Downloads", "2")
    (new / "_internal").mkdir()
    (new / "_internal" / "python.dll").write_text("x")
    (new / "bank.pdf").write_text("mine")
    install.copy_program(new, tmp_path / "app")
    assert sorted(p.name for p in (tmp_path / "app").iterdir()) == [install.PROGRAM, "_internal"]


@pytest.mark.parametrize("answers, installed", [([True, True], [True]), ([True, False], [False]), ([False], [])])
def test_a_downloaded_copy_asks_before_installing(tmp_path, monkeypatch, answers, installed):
    monkeypatch.setenv("SCREEN_TUTOR_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "executable", str(tmp_path / install.PROGRAM))
    done, left = [], list(answers)
    monkeypatch.setattr(install, "_yes", lambda _text: left.pop(0))
    monkeypatch.setattr(install, "install", done.append)
    assert install.offer() == answers[0] and done == installed and not left


def test_the_installed_copy_never_asks(monkeypatch):
    monkeypatch.setattr(sys, "executable", str(install.place() / install.PROGRAM))
    monkeypatch.setattr(install, "_yes", lambda _text: pytest.fail("must not ask"))
    assert not install.offer()


def test_without_a_build_it_only_explains(monkeypatch):
    monkeypatch.setattr(install, "_close_running", lambda: pytest.fail("must not get this far"))
    with pytest.raises(SystemExit, match="Build the app first"):
        install.install()

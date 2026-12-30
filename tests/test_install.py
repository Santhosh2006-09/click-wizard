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


def test_without_a_build_it_only_explains(monkeypatch):
    monkeypatch.setattr(install, "_close_running", lambda: pytest.fail("must not get this far"))
    with pytest.raises(SystemExit, match="Build the app first"):
        install.install()

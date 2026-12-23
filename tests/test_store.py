import pytest

from screentutor.store import Log, Settings, home


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("SCREEN_TUTOR_HOME", str(tmp_path / "data"))


def test_settings_survive_a_restart():
    settings = Settings.load()
    settings.set_limits("60", "2.5")
    settings.tasks["Tidy"] = "Sort my notes \u00e9"
    settings.save()
    assert Settings.load() == settings and Settings.load().steps == 60


@pytest.mark.parametrize("text", ["", "[]", "{", '{"dollars": 9999}', '{"steps": "many"}', '{"tasks": 3}'])
def test_a_damaged_file_gives_safe_limits(text):
    home().mkdir()
    (home() / "settings.json").write_text(text)
    assert Settings.load() == Settings()


@pytest.mark.parametrize("steps, dollars", [(0, 1), (500, 1), (10, 0), (10, 100), ("x", 1), (10, "nan")])
def test_limits_have_limits(steps, dollars):
    with pytest.raises(ValueError):
        Settings().set_limits(steps, dollars)


def test_log_keeps_one_line_each_and_clears():
    log = Log()
    log.add("Clicked\nInsert")
    log.add("Allowed Excel")
    assert [line[21:] for line in log.path.read_text().splitlines()] == ["Clicked Insert", "Allowed Excel"]
    log.clear()
    log.clear()
    assert not log.path.exists()


def test_spending_adds_up_by_month():
    from screentutor.store import Spending

    spending = Spending()
    spending.add(0.25)
    spending.add(0.5)
    assert Spending().this_month() == 0.75
    spending.path.write_text("damaged")
    assert spending.this_month() == 0


def test_every_setting_survives_a_restart():
    settings = Settings(careful=True, read_aloud=True, blocked=["WhatsApp"], month_dollars=5,
                        later=[["2026-12-25T09:00:00", "Tidy up"]])
    settings.save()
    assert Settings.load() == settings

from typer.testing import CliRunner

from regridiq.cli import app
from regridiq.config import get_settings
from regridiq.steps import NotBuiltYet

runner = CliRunner()


def test_help_lists_every_command():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("info", "plan", "data", "physics", "simulate", "surge", "agent", "serve"):
        assert command in result.output


def test_info_shows_the_setup(isolated_db):
    result = runner.invoke(app, ["info"])
    assert result.exit_code == 0, result.output
    assert "Build steps" in result.output


def test_info_never_shows_the_database_password(monkeypatch):
    monkeypatch.setenv(
        "REGRIDIQ_DATABASE_URL", "postgresql://regridiq:s3cret@db.example.org/regridiq"
    )
    get_settings.cache_clear()
    try:
        result = runner.invoke(app, ["info"])
    finally:
        get_settings.cache_clear()
    assert result.exit_code == 0, result.output
    assert "db.example.org" in result.output
    assert "s3cret" not in result.output


def test_download_list_shows_the_precon_archives():
    result = runner.invoke(app, ["data", "download", "--list"])
    assert result.exit_code == 0, result.output
    assert "precon-1-10" in result.output


def test_an_unknown_data_group_is_refused():
    result = runner.invoke(app, ["data", "download", "--group", "nope", "--list"])
    assert result.exit_code != 0


def test_unbuilt_steps_say_which_step_they_need():
    result = runner.invoke(app, ["simulate", "compare"])
    assert isinstance(result.exception, NotBuiltYet)
    assert result.exception.step == 3

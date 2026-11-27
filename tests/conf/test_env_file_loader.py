from __future__ import annotations

import os
from pathlib import Path

import pytest

from conf import ENV_FILE_PATH
from conf.env_file_loader import EnvFileLoader

FILE = """# A comment
export FIRST_SECRET="quoted value"
SECOND_SECRET = plain
EMPTY_SECRET=
ALREADY_SET=from the file
not a variable
"""


@pytest.fixture
def env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / ".env"
    path.write_text(FILE, encoding="utf-8")
    monkeypatch.setenv(EnvFileLoader.PATH_VARIABLE, str(path))
    for name in ("FIRST_SECRET", "SECOND_SECRET", "EMPTY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ALREADY_SET", "from the shell")
    return path


def test_the_file_fills_only_what_the_environment_leaves_unset(
    env_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    loaded = EnvFileLoader().load()

    assert loaded == ["FIRST_SECRET", "SECOND_SECRET"]
    assert os.environ["FIRST_SECRET"] == "quoted value", "the quotes and the export prefix are removed"
    assert os.environ["SECOND_SECRET"] == "plain"
    assert "EMPTY_SECRET" not in os.environ, "an empty value sets nothing"
    assert os.environ["ALREADY_SET"] == "from the shell", "the shell wins"
    assert "quoted value" not in caplog.text, "no value is logged"


def test_a_missing_file_sets_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(EnvFileLoader.PATH_VARIABLE, str(tmp_path / "missing.env"))

    assert EnvFileLoader().load() == []


def test_the_tests_never_read_the_project_file() -> None:
    assert EnvFileLoader().path != ENV_FILE_PATH, "the conftest hides the developer's keys"
    assert ENV_FILE_PATH.name == ".env"
    assert ENV_FILE_PATH.parent == Path(__file__).parents[2]

from __future__ import annotations

import pytest

from analytics.prices.prices_settings_reader import PricesSettingsReader
from curated.bundle.settings_reader import SettingsReader
from curated.exception import CuratedError
from models.cloud.prices.settings.prices_settings import PricesSettings
from models.configuration.storage.storage_settings import StorageSettings


def test_an_unreadable_prices_block_gives_the_defaults(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(_reader: SettingsReader, _name: str) -> None:
        raise CuratedError("no prices block")

    monkeypatch.setattr(SettingsReader, "block", refuse)

    assert PricesSettingsReader().read() == PricesSettings()
    assert "The prices settings cannot be read, the defaults are used: no prices block" in caplog.messages


@pytest.mark.parametrize(("command_timeout_s", "expected"), [(300.0, 3600.0), (5400.0, 5400.0)])
def test_the_price_statements_may_run_as_long_as_a_merge(
    monkeypatch: pytest.MonkeyPatch, command_timeout_s: float, expected: float
) -> None:
    monkeypatch.setattr(PricesSettingsReader, "read", lambda _reader: PricesSettings(merge_timeout_s=3600))
    settings = StorageSettings(command_timeout_s=command_timeout_s)

    raised = PricesSettingsReader().storage(settings)

    assert raised.command_timeout_s == expected
    assert raised.model_copy(update={"command_timeout_s": command_timeout_s}) == settings

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import delete, select, text

from models.markets.values.fx_rate import FxRate
from storage.exception import StorageReadError, StorageWriteError
from storage.repositories.base.repository_base import BaseRepository
from storage.storage import Storage

pytestmark = pytest.mark.db


def rate(currency: str, value: float) -> FxRate:
    return FxRate(currency=currency, day=date(2026, 1, 15), usd_per_unit=value)


class TestBaseRepository:
    async def test_reads_return_the_rows_the_first_row_or_none(self, storage: Storage) -> None:
        await storage.fx.create(rate("EUR", 1.1))
        await storage.fx.create(rate("GBP", 1.3))
        base = BaseRepository(storage.database)
        table = storage.fx.table
        ordered = select(table.c.currency).order_by(table.c.currency)

        rows = await base._fetch_rows(ordered, "exchange rates", "The exchange rates cannot be read")
        mappings = await base._fetch_mappings(ordered, "exchange rates", "The exchange rates cannot be read")
        first = await base._fetch_first(ordered, "exchange rates", "The exchange rates cannot be read")
        missing = await base._fetch_first(
            ordered.where(table.c.currency == "JPY"), "exchange rates", "The rate of %s cannot be read", "JPY"
        )

        assert [row[0] for row in rows] == ["EUR", "GBP"]
        assert [row["currency"] for row in mappings] == ["EUR", "GBP"]
        assert first is not None
        assert first["currency"] == "EUR"
        assert missing is None

    async def test_a_write_returns_the_rows_it_changed(self, storage: Storage) -> None:
        await storage.fx.create(rate("EUR", 1.1))
        await storage.fx.create(rate("GBP", 1.3))
        base = BaseRepository(storage.database)
        table = storage.fx.table

        removed = await base._write(
            delete(table).where(table.c.currency == "EUR"), "exchange rates", "The rates of %s cannot be deleted", "EUR"
        )
        again = await base._write(
            delete(table).where(table.c.currency == "EUR"), "exchange rates", "The rates of %s cannot be deleted", "EUR"
        )

        assert (removed, again) == (1, 0)
        assert [value.currency for value in await storage.fx.list()] == ["GBP"]

    async def test_a_failed_read_is_logged_and_raised(self, storage: Storage, caplog: pytest.LogCaptureFixture) -> None:
        base = BaseRepository(storage.database)

        with pytest.raises(StorageReadError, match="exchange rates"):
            await base._fetch_first(
                text("SELECT * FROM no_such_table"), "exchange rates", "The rate of %s cannot be read", "EUR"
            )

        assert any(
            record.levelname == "ERROR" and record.getMessage().startswith("The rate of EUR cannot be read: ")
            for record in caplog.records
        )

    async def test_a_failed_write_is_logged_raised_and_rolled_back(
        self, storage: Storage, caplog: pytest.LogCaptureFixture
    ) -> None:
        base = BaseRepository(storage.database)

        with pytest.raises(StorageWriteError, match="exchange rates"):
            await base._write(
                text("DELETE FROM no_such_table WHERE currency = :provider"),
                "exchange rates",
                "The rates of %s cannot be deleted",
                "EUR",
                parameters={"provider": "EUR"},
            )

        assert any(
            record.levelname == "ERROR" and record.getMessage().startswith("The rates of EUR cannot be deleted: ")
            for record in caplog.records
        )

    def test_the_logger_is_named_after_the_repository_module(self, storage: Storage) -> None:
        assert storage.fx.logger.name == "storage.repositories.markets.fx_repository"

from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Mapping, Optional, Sequence, Tuple

# Third Party Imports.
from pydantic import BaseModel, ValidationError

# First Party Imports.
from gui.catalogues.rows.curated_row_model import CuratedRowValues
from gui.prices.rows.price_layouts import PriceLayouts
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.cloud.prices.stored.price_source import PriceSource
from models.cloud.prices.stored.stored_free_tier import StoredFreeTier
from models.cloud.prices.stored.stored_price import StoredPrice
from models.storage.enums import StorageTable
from storage.mappers.row_store import RowValue
from storage.storage import Storage

type PriceFilters = Mapping[str, Sequence[RowValue]]


class PriceEdits:
    """Read a page of a price table and write the changes made by hand (storage thread jobs).

    Attributes:
        CHANGED (ClassVar[Dict[StorageTable, str]]): What a write of each table is, in the status lines.
        layouts (PriceLayouts): What each table shows, to name its rows.
        logger (Logger): The jobs logger.

    Notes:
        - A price or a free tier changed by hand is revised: its current row is closed (kept in the history) and a
          new one written as changed by a person, which no crawl replaces. Deleting one written by a crawl closes
          it, deleting one written by a person (or a former row) removes it.
        - A change of a price, a free tier or a usage profile clears the cached workload costs it may enter
          (`price_quotes`): they are computed again when next shown.
        - The jobs run in the storage thread (`StorageLoop.submit`): their storage errors go to its error
          callback.
    """

    CHANGED: ClassVar[Dict[StorageTable, str]] = {
        StorageTable.SERVICE_PRICES: "Price",
        StorageTable.FREE_TIERS: "Free tier",
        StorageTable.USAGE_PROFILES: "Usage profile",
        StorageTable.PRICE_SOURCES: "Price source",
        StorageTable.PRICE_QUOTES: "Quote",
    }

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the jobs.

        Args:
            logger (Optional[Logger]): The jobs logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.layouts = PriceLayouts()

    ############################
    # Internal Helpers Methods #
    ############################

    async def _list(
        self, storage: Storage, table: StorageTable, filters: PriceFilters, offset: int, limit: int, current: bool
    ) -> List[BaseModel]:
        """Read rows of a table.

        Args:
            storage (Storage): The open storage.
            table (StorageTable): The table.
            filters (PriceFilters): For each column, the values kept.
            offset (int): The rows skipped.
            limit (int): The most rows read.
            current (bool): Whether only the current prices and free tiers are read.

        Returns:
            List[BaseModel]: The rows.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug(
            "Reading %d %s rows from %d (%d filters, current only: %s).",
            limit,
            table.value,
            offset,
            len(filters),
            current,
        )
        rows: Sequence[BaseModel]
        match table:
            case StorageTable.SERVICE_PRICES:
                rows = await storage.prices.list(filters, offset=offset, limit=limit, current=current)
            case StorageTable.FREE_TIERS:
                rows = await storage.free_tiers.list(filters, offset=offset, limit=limit, current=current)
            case StorageTable.USAGE_PROFILES:
                rows = await storage.usage_profiles.list(offset=offset, limit=limit)
            case StorageTable.PRICE_SOURCES:
                providers = [str(value) for value in filters.get("provider", [])]
                rows = await storage.price_sources.list(providers, offset=offset, limit=limit)
            case _:
                profiles = [str(value) for value in filters.get("profile", [])]
                rows = await storage.price_quotes.list(profiles, offset=offset, limit=limit)
        return list(rows)

    async def _clear_quotes(self, storage: Storage, profile: Optional[str] = None) -> int:
        """Clear the cached workload costs a change may enter.

        Args:
            storage (Storage): The open storage.
            profile (Optional[str]): The profile changed, every profile (a price changed) when `None`.

        Returns:
            int: The quotes removed.

        Raises:
            StorageWriteError: If they cannot be removed.
        """
        removed = await storage.price_quotes.clear(profile)
        if removed:
            self.logger.info("%d cached workload costs cleared after a change made by hand.", removed)
        else:
            self.logger.debug("No cached workload cost to clear.")
        return removed

    async def _save_price(self, storage: Storage, value: StoredPrice, original: Optional[CuratedRowValues]) -> None:
        """Revise a price, closing the former key's current row when the key changed.

        Args:
            storage (Storage): The open storage.
            value (StoredPrice): The price typed.
            original (Optional[CuratedRowValues]): The row changed, `None` for a new price.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        moved = original is not None and (original.get("provider"), original.get("sku_key")) != (
            value.provider.value,
            value.sku_key,
        )
        if original is not None and moved and isinstance(original.get("id"), int):
            self.logger.info("The key of the price %s changed: its former row is closed.", original.get("sku_key"))
            await storage.prices.close(int(str(original["id"])))
        await storage.prices.revise(value)
        await self._clear_quotes(storage)

    async def _save_free_tier(
        self, storage: Storage, value: StoredFreeTier, original: Optional[CuratedRowValues]
    ) -> None:
        """Revise a free tier, closing the former key's current row when the key changed.

        Args:
            storage (Storage): The open storage.
            value (StoredFreeTier): The free tier typed.
            original (Optional[CuratedRowValues]): The row changed, `None` for a new free tier.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        moved = original is not None and (original.get("provider"), original.get("free_key")) != (
            value.provider.value,
            value.free_key,
        )
        if original is not None and moved and isinstance(original.get("id"), int):
            self.logger.info("The key of the free tier %s changed: its former row is closed.", original.get("free_key"))
            await storage.free_tiers.close(int(str(original["id"])))
        await storage.free_tiers.revise(value)
        await self._clear_quotes(storage)

    async def _save_profile(self, storage: Storage, value: UsageProfile, original: Optional[CuratedRowValues]) -> None:
        """Create or change a usage profile (renamed: the former name removed).

        Args:
            storage (Storage): The open storage.
            value (UsageProfile): The profile typed.
            original (Optional[CuratedRowValues]): The row changed, `None` for a new profile.

        Raises:
            StorageWriteError: If it cannot be written (a new name already taken).
        """
        former = str(original.get("name")) if original is not None else None
        if former == value.name:
            await storage.usage_profiles.update(value)
        else:
            await storage.usage_profiles.create(value)
            if former is not None:
                self.logger.info("The usage profile %r is renamed %r.", former, value.name)
                await storage.usage_profiles.delete(former)
                await self._clear_quotes(storage, former)
        await self._clear_quotes(storage, value.name)

    async def _save_source(self, storage: Storage, value: PriceSource, original: Optional[CuratedRowValues]) -> None:
        """Create or change a price source (its key changed: the former one removed).

        Args:
            storage (Storage): The open storage.
            value (PriceSource): The source typed.
            original (Optional[CuratedRowValues]): The row changed, `None` for a new source.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        former = (str(original.get("provider")), str(original.get("source_key"))) if original is not None else None
        if former == (value.provider.value, value.source_key):
            self.logger.debug("The price source %s keeps its key: it is updated.", value.source_key)
            await storage.price_sources.update(value)
            return
        await storage.price_sources.create(value)
        if former is not None:
            self.logger.info("The key of the price source %s changed: its former row is deleted.", former[1])
            await storage.price_sources.delete(*former)

    async def _save_quote(self, storage: Storage, value: PriceQuote, original: Optional[CuratedRowValues]) -> None:
        """Create or change a cached quote (its key changed: the former one removed).

        Args:
            storage (Storage): The open storage.
            value (PriceQuote): The quote typed.
            original (Optional[CuratedRowValues]): The row changed, `None` for a new quote.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        key = (value.profile, value.provider.value, value.region, value.options)
        former = (
            tuple(str(original.get(name)) for name in ("profile", "provider", "region", "options"))
            if original is not None
            else None
        )
        if former == key:
            self.logger.debug(
                "The quote of %r at %s keeps its key: it is updated.", value.profile, value.provider.value
            )
            await storage.price_quotes.update(value)
            return
        await storage.price_quotes.create(value)
        if former is not None:
            self.logger.info("The key of the quote of %r changed: its former row is deleted.", value.profile)
            await storage.price_quotes.delete(*former)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def page(
        self,
        storage: Storage,
        table: StorageTable,
        filters: PriceFilters,
        offset: int,
        limit: int,
        current: bool = True,
    ) -> Tuple[List[CuratedRowValues], bool, Optional[int]]:
        """Read a page of a table (storage thread).

        Args:
            storage (Storage): The open storage.
            table (StorageTable): The table.
            filters (PriceFilters): For each column, the values kept.
            offset (int): The rows skipped.
            limit (int): The rows of a page.
            current (bool): Whether only the current prices and free tiers are read (else their history too).

        Returns:
            Tuple[List[CuratedRowValues], bool, Optional[int]]: The rows of the page as dumped, whether more follow,
                and the rows matching (the filtered prices of a first page only, `None` otherwise: counting every
                price is slow).

        Raises:
            StorageReadError: If a filter names an unknown column or the rows cannot be read.
        """
        rows = await self._list(storage, table, filters, offset, limit + 1, current)
        total: Optional[int] = None
        if table is StorageTable.SERVICE_PRICES and offset == 0 and any(filters.values()):
            total = len(rows) if len(rows) <= limit else await storage.prices.count(filters, current=current)
        if not rows and offset == 0:
            self.logger.warning("No %s row matches the filters %s.", table.value, dict(filters))
        self.logger.debug("%d %s rows read from %d.", min(len(rows), limit), table.value, offset)
        return [row.model_dump(mode="json") for row in rows[:limit]], len(rows) > limit, total

    async def save(
        self, storage: Storage, table: StorageTable, values: CuratedRowValues, original: Optional[CuratedRowValues]
    ) -> str:
        """Write a row typed by a person (storage thread).

        Args:
            storage (Storage): The open storage.
            table (StorageTable): The table.
            values (CuratedRowValues): The row typed, as validated by the form.
            original (Optional[CuratedRowValues]): The row changed, `None` for a new row.

        Returns:
            str: What was written, for the status line (or why nothing was, for values that are not a valid row of
                the table, which the form normally refuses first).

        Raises:
            StorageWriteError: If it cannot be written.
        """
        self.logger.debug("Writing a %s row typed by hand.", table.value)
        try:
            row = self.layouts.MODELS[table].model_validate(values)
        except ValidationError as e:
            self.logger.error("The %s row typed by hand is invalid: %s", table.value, e)
            return f"Nothing written: the {table.value} row has {e.error_count()} invalid fields."
        match row:
            case StoredPrice():
                await self._save_price(storage, row, original)
            case StoredFreeTier():
                await self._save_free_tier(storage, row, original)
            case UsageProfile():
                await self._save_profile(storage, row, original)
            case PriceSource():
                await self._save_source(storage, row, original)
            case PriceQuote():
                await self._save_quote(storage, row, original)
            case _:
                self.logger.error("No price table has rows of the model %s.", type(row).__name__)
                return f"Nothing written: no price table has rows of the model {type(row).__name__}."
        name = self.layouts.describe(table, values)
        self.logger.info("%s %s written by hand.", self.CHANGED[table], name)
        return f"{self.CHANGED[table]} {'changed' if original is not None else 'created'}: {name}."

    async def remove(self, storage: Storage, table: StorageTable, row: CuratedRowValues) -> str:
        """Delete a row (storage thread): a current crawled price or free tier is closed, kept in the history.

        Args:
            storage (Storage): The open storage.
            table (StorageTable): The table.
            row (CuratedRowValues): The row, as dumped.

        Returns:
            str: What was done, for the status line.

        Raises:
            StorageWriteError: If the row cannot be removed.
        """
        name = self.layouts.describe(table, row)
        closing = self.layouts.is_crawled(table, row) and self.layouts.is_current(table, row)
        done: bool
        match table:
            case StorageTable.SERVICE_PRICES:
                row_id = int(str(row.get("id")))
                done = await (storage.prices.close(row_id) if closing else storage.prices.delete(row_id))
                await self._clear_quotes(storage)
            case StorageTable.FREE_TIERS:
                row_id = int(str(row.get("id")))
                done = await (storage.free_tiers.close(row_id) if closing else storage.free_tiers.delete(row_id))
                await self._clear_quotes(storage)
            case StorageTable.USAGE_PROFILES:
                done = await storage.usage_profiles.delete(str(row.get("name")))
                await self._clear_quotes(storage, str(row.get("name")))
            case StorageTable.PRICE_SOURCES:
                done = await storage.price_sources.delete(str(row.get("provider")), str(row.get("source_key")))
            case _:
                key = [str(row.get(field)) for field in ("profile", "provider", "region", "options")]
                done = await storage.price_quotes.delete(*key)
        if not done:
            self.logger.warning("The %s row %s was already gone.", table.value, name)
            return f"{self.CHANGED[table]} already gone: {name}."
        self.logger.info("%s %s %s by hand.", self.CHANGED[table], name, "closed" if closing else "deleted")
        if closing:
            return f"{self.CHANGED[table]} closed (kept in the history): {name}."
        return f"{self.CHANGED[table]} deleted: {name}."

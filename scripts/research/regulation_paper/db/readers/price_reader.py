from __future__ import annotations

# Standard Library Imports.
import json
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, List, Optional, Sequence

# Third Party Imports.
import asyncpg

# First Party Imports.
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.data.price_row import PriceRow
from scripts.research.regulation_paper.models.prices.usd_rate import UsdRate


class PriceReader:
    """Read the stored prices and exchange rates of the cloud-survey database.

    Attributes:
        HISTORY_QUERY (ClassVar[Path]): The query reading every version of a provider's prices.
        USD_RATES_QUERY (ClassVar[Path]): The query reading the latest exchange rates.
        database (Database): The open database.
        logger (Logger): The reader logger.
    """

    HISTORY_QUERY: ClassVar[Path] = Database.QUERY_FOLDER / "price-history.sql"
    USD_RATES_QUERY: ClassVar[Path] = Database.QUERY_FOLDER / "usd-rates.sql"

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database

    ############################
    # Internal Helpers Methods #
    ############################

    def _row(self, record: asyncpg.Record) -> PriceRow:
        """Read a price row.

        Args:
            record (asyncpg.Record): The row, `attributes` as JSON text (other columns ignored).

        Returns:
            PriceRow: The price.
        """
        self.logger.debug("Read a price row.")
        values = dict(record)
        values["attributes"] = json.loads(str(values["attributes"] or "{}"))
        return PriceRow.model_validate(values)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def history(
        self, provider: str, regions: Sequence[str], families: Sequence[str], services: Sequence[str]
    ) -> List[PriceRow]:
        """Read every version of a provider's prices.

        Args:
            provider (str): The provider.
            regions (Sequence[str]): Only these regions, every one when empty.
            families (Sequence[str]): Only these families, every one when empty.
            services (Sequence[str]): Only these services, every one when empty.

        Returns:
            List[PriceRow]: The priced rows, every version.

        Raises:
            DatabaseError: If the prices cannot be read.
        """
        self.logger.info(
            "Read every version of a provider's prices (provider=%s, regions=%d, families=%d, services=%d).",
            provider,
            len(regions),
            len(families),
            len(services),
        )
        records = await self.database.select(
            self.HISTORY_QUERY,
            provider=provider,
            regions=list(regions) or None,
            families=list(families) or None,
            services=list(services) or None,
        )
        return [self._row(record) for record in records]

    async def usd_rates(self, currencies: Sequence[str]) -> List[UsdRate]:
        """Read the latest exchange rate of currencies.

        Args:
            currencies (Sequence[str]): The currencies.

        Returns:
            List[UsdRate]: The latest rate of each currency with one.

        Raises:
            DatabaseError: If the rates cannot be read.
        """
        self.logger.info("Read the latest exchange rate of currencies (currencies=%d).", len(currencies))
        if not currencies:
            return []
        records = await self.database.select(self.USD_RATES_QUERY, currencies=list(currencies))
        return [UsdRate(currency=record["currency"], usd_per_unit=float(record["usd_per_unit"])) for record in records]

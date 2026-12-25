from __future__ import annotations

# Standard Library Imports.
import json
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, List, Optional, Sequence

# First Party Imports.
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.data.usage_item import UsageItem
from scripts.research.regulation_paper.models.enums import PaperProvider
from scripts.research.regulation_paper.models.prices.item_price import ItemPrice


class ItemPriceReader:
    """Read, for use-case items, the cheapest current unit price at each provider of the cloud-survey database.

    Attributes:
        ARM_PATTERN (ClassVar[str]): ARM processors, left out (the use cases assume x86).
        AWS_ARM_TYPE (ClassVar[str]): The AWS instance types on ARM (Graviton), left out.
        BYOL_PATTERN (ClassVar[str]): Bring-your-own-licence prices, left out (they omit the licence).
        ARCHIVE_PATTERN (ClassVar[str]): Archive storage classes, priced only for an archive concept.
        INFREQUENT_PATTERN (ClassVar[str]): Infrequent-access storage classes, left out.
        QUERY (ClassVar[Path]): The query file reading the cheapest prices.
        database (Database): The open database.
        logger (Logger): The reader logger.

    Notes:
        A price belongs to an item's concept when its product is a member of the concept, when its product shares
        a service category with a member, when its family is one of the members' price families (at a provider
        without member), or when a price link ties it to a member. It prices the item when it is current, paid,
        the first tier, in the item's unit, model and term, with at least the item's vCPUs and memory, and with its
        operating system (or none stated). Dedicated hosts, ARM and bring-your-own-licence prices are left out.
        Prices in other currencies are converted at the latest exchange rate. Every region counts.
    """

    ARM_PATTERN: ClassVar[str] = "graviton|arm64|aarch64|ampere|cobalt|axion|kunpeng|yitian"
    AWS_ARM_TYPE: ClassVar[str] = "^[a-z]+[0-9]+g[a-z]*\\."
    BYOL_PATTERN: ClassVar[str] = "bring your own licen[cs]e|byol"
    ARCHIVE_PATTERN: ClassVar[str] = (
        "glacier|deep archive|archive|coldline|cold storage|\\mcold\\M|int-daa|int-aa-|archiveaccess|daastorage"
    )
    INFREQUENT_PATTERN: ClassVar[str] = (
        "infrequent|nearline|\\mcool\\M|standard-ia|one zone-ia|onezone_ia|standard_ia|int-ia-|int-aia|iastorage"
    )
    QUERY: ClassVar[Path] = Database.QUERY_FOLDER / "item-cheapest-prices.sql"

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

    def _specs(self, items: Sequence[UsageItem]) -> str:
        """Describe the items for the query.

        Args:
            items (Sequence[UsageItem]): The items, each priced by its concept or else its family.

        Returns:
            str: The items as a JSON array, each with its position as `id`.
        """
        self.logger.debug("Describe the items for the query (items=%d).", len(items))
        specs = [
            {
                "id": position,
                "name": item.concept or item.family,
                "by_family": item.concept is None,
                "unit": item.unit,
                "model": item.model,
                "term": item.term,
                "vcpu": item.minimums.get("vcpu"),
                "memory_gib": item.minimums.get("memory_gib"),
                "os": item.os,
                "archive": "archive" in (item.concept or item.family or "").casefold(),
            }
            for position, item in enumerate(items)
        ]
        return json.dumps(specs)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def cheapest(self, items: Sequence[UsageItem]) -> List[ItemPrice]:
        """Read the cheapest unit price of each item at each provider.

        Args:
            items (Sequence[UsageItem]): The items, each with a concept or a family.

        Returns:
            List[ItemPrice]: The cheapest unit price of each item (by its position) at each provider pricing it.

        Raises:
            DatabaseError: If the prices cannot be read.
        """
        self.logger.info("Read the cheapest unit price of each item at each provider (items=%d).", len(items))
        if not items:
            return []
        records = await self.database.select(
            self.QUERY,
            specs=self._specs(items),
            units=sorted({item.unit for item in items}),
            models=sorted({item.model for item in items}),
            arm_pattern=self.ARM_PATTERN,
            aws=PaperProvider.AWS.value,
            aws_arm_type=self.AWS_ARM_TYPE,
            byol_pattern=self.BYOL_PATTERN,
            archive_pattern=self.ARCHIVE_PATTERN,
            infrequent_pattern=self.INFREQUENT_PATTERN,
        )
        prices = [
            ItemPrice(item=record["id"], provider=record["provider"], usd_per_unit=float(record["usd"]))
            for record in records
        ]
        self.logger.info("Cheapest prices of %d items read: %d item-provider pairs.", len(items), len(records))
        return prices

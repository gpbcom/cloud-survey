from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Set, Tuple

# Third Party Imports.
from pydantic import BaseModel, JsonValue

# First Party Imports.
from gui.catalogues.rows.curated_row_model import CuratedRowValues
from models.cloud.enums import (
    CloudProvider,
    FreeTierKind,
    PriceModel,
    PriceOrigin,
    PriceSourceKind,
    PriceSourceStatus,
    PriceTerm,
    PriceUnit,
)
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.cloud.prices.stored.price_source import PriceSource
from models.cloud.prices.stored.stored_free_tier import StoredFreeTier
from models.cloud.prices.stored.stored_price import StoredPrice
from models.storage.enums import StorageTable


class PriceLayouts:
    """What each price table shows and how its rows are edited: its columns, model, filters and hidden fields.

    Attributes:
        TABLES (ClassVar[List[StorageTable]]): The price tables, in the order of the Prices manager.
        TITLES (ClassVar[Dict[StorageTable, str]]): The title of each table.
        MODELS (ClassVar[Dict[StorageTable, type[BaseModel]]]): The model of the rows of each table.
        COLUMNS (ClassVar[Dict[StorageTable, List[Tuple[str, str]]]]): The header and the field of each column.
        KEYS (ClassVar[Dict[StorageTable, List[str]]]): The fields naming a row (confirmations, status lines).
        HIDDEN (ClassVar[Dict[StorageTable, Set[str]]]): The fields the form never shows (set by the storage).
        JSON_FIELDS (ClassVar[Dict[StorageTable, Set[str]]]): The fields typed as JSON.
        FILTERS (ClassVar[Dict[StorageTable, List[str]]]): The columns each table is filtered on in the manager.
        CHOICES (ClassVar[Dict[str, type[StrEnum]]]): The values of the filters taking one of a list.
        HISTORY (ClassVar[Set[StorageTable]]): The tables keeping their former rows (a validity span).
        TEMPLATES (ClassVar[Dict[StorageTable, CuratedRowValues]]): The values a new row starts from.
        NUMBERS (ClassVar[Set[str]]): The fields shown as numbers (aligned right, trailing zeros dropped).
        logger (Logger): The layouts logger.

    Notes:
        - The rows are handled as their JSON dump (`model_dump(mode="json")`), as the Catalogues manager does, so
          that the same form (`RowEditorDialog`) edits every table.
        - The fingerprint of a new price is a placeholder: the storage computes it when the row is written.
    """

    TABLES: ClassVar[List[StorageTable]] = [
        StorageTable.SERVICE_PRICES,
        StorageTable.FREE_TIERS,
        StorageTable.USAGE_PROFILES,
        StorageTable.PRICE_SOURCES,
        StorageTable.PRICE_QUOTES,
    ]
    TITLES: ClassVar[Dict[StorageTable, str]] = {
        StorageTable.SERVICE_PRICES: "Prices",
        StorageTable.FREE_TIERS: "Free tiers",
        StorageTable.USAGE_PROFILES: "Usage profiles",
        StorageTable.PRICE_SOURCES: "Price sources",
        StorageTable.PRICE_QUOTES: "Quotes",
    }
    MODELS: ClassVar[Dict[StorageTable, type[BaseModel]]] = {
        StorageTable.SERVICE_PRICES: StoredPrice,
        StorageTable.FREE_TIERS: StoredFreeTier,
        StorageTable.USAGE_PROFILES: UsageProfile,
        StorageTable.PRICE_SOURCES: PriceSource,
        StorageTable.PRICE_QUOTES: PriceQuote,
    }
    COLUMNS: ClassVar[Dict[StorageTable, List[Tuple[str, str]]]] = {
        StorageTable.SERVICE_PRICES: [
            ("Provider", "provider"),
            ("Service", "service"),
            ("Region", "region"),
            ("Unit", "unit"),
            ("Tier", "tier"),
            ("Model", "model"),
            ("Term", "term"),
            ("Price", "price"),
            ("Currency", "currency"),
            ("SKU", "sku_key"),
            ("Origin", "origin"),
            ("Since", "valid_from"),
        ],
        StorageTable.FREE_TIERS: [
            ("Provider", "provider"),
            ("Service", "service"),
            ("Kind", "kind"),
            ("Quantity", "quantity"),
            ("Unit", "unit"),
            ("Period", "period"),
            ("Region", "region_scope"),
            ("Conditions", "conditions"),
            ("Origin", "origin"),
        ],
        StorageTable.USAGE_PROFILES: [
            ("Name", "name"),
            ("Segment", "segment"),
            ("Employees", "employees"),
            ("Description", "description"),
            ("Items", "items"),
            ("Origin", "origin"),
        ],
        StorageTable.PRICE_SOURCES: [
            ("Provider", "provider"),
            ("Source", "source_key"),
            ("Status", "status"),
            ("Rows", "rows"),
            ("Version", "version"),
            ("Read", "fetched_at"),
        ],
        StorageTable.PRICE_QUOTES: [
            ("Profile", "profile"),
            ("Provider", "provider"),
            ("Region", "region"),
            ("Options", "options"),
            ("Monthly", "monthly_total"),
            ("Currency", "currency"),
            ("Computed", "computed_at"),
        ],
    }
    KEYS: ClassVar[Dict[StorageTable, List[str]]] = {
        StorageTable.SERVICE_PRICES: ["provider", "service", "region", "sku_key"],
        StorageTable.FREE_TIERS: ["provider", "service", "free_key"],
        StorageTable.USAGE_PROFILES: ["name"],
        StorageTable.PRICE_SOURCES: ["provider", "source_key"],
        StorageTable.PRICE_QUOTES: ["profile", "provider", "region", "options"],
    }
    HIDDEN: ClassVar[Dict[StorageTable, Set[str]]] = {
        StorageTable.SERVICE_PRICES: {"id", "fingerprint", "origin", "edited", "valid_from", "valid_to"},
        StorageTable.FREE_TIERS: {"id", "fingerprint", "origin", "edited", "valid_from", "valid_to"},
        StorageTable.USAGE_PROFILES: {"origin", "edited"},
        StorageTable.PRICE_SOURCES: set(),
        StorageTable.PRICE_QUOTES: set(),
    }
    JSON_FIELDS: ClassVar[Dict[StorageTable, Set[str]]] = {
        StorageTable.SERVICE_PRICES: {"attributes"},
        StorageTable.FREE_TIERS: set(),
        StorageTable.USAGE_PROFILES: {"items"},
        StorageTable.PRICE_SOURCES: set(),
        StorageTable.PRICE_QUOTES: {"breakdown"},
    }
    FILTERS: ClassVar[Dict[StorageTable, List[str]]] = {
        StorageTable.SERVICE_PRICES: ["provider", "service", "region", "unit", "model", "origin"],
        StorageTable.FREE_TIERS: ["provider", "service", "kind", "origin"],
        StorageTable.USAGE_PROFILES: [],
        StorageTable.PRICE_SOURCES: ["provider"],
        StorageTable.PRICE_QUOTES: ["profile"],
    }
    CHOICES: ClassVar[Dict[str, type[StrEnum]]] = {
        "provider": CloudProvider,
        "unit": PriceUnit,
        "model": PriceModel,
        "term": PriceTerm,
        "origin": PriceOrigin,
        "kind": FreeTierKind,
        "status": PriceSourceStatus,
    }
    HISTORY: ClassVar[Set[StorageTable]] = {StorageTable.SERVICE_PRICES, StorageTable.FREE_TIERS}
    TEMPLATES: ClassVar[Dict[StorageTable, CuratedRowValues]] = {
        StorageTable.SERVICE_PRICES: {
            "region": "global",
            "unit": PriceUnit.HOUR.value,
            "unit_raw": "hour",
            "currency": "USD",
            "source_kind": PriceSourceKind.USER.value,
            "fingerprint": "manual",
            "attributes": {},
        },
        StorageTable.FREE_TIERS: {
            "kind": FreeTierKind.ALWAYS_FREE.value,
            "region_scope": "global",
            "source_kind": PriceSourceKind.USER.value,
            "fingerprint": "manual",
        },
        StorageTable.USAGE_PROFILES: {"description": "", "items": []},
        StorageTable.PRICE_SOURCES: {"status": PriceSourceStatus.FETCHED.value, "rows": 0},
        StorageTable.PRICE_QUOTES: {"options": "default", "currency": "USD", "breakdown": []},
    }
    NUMBERS: ClassVar[Set[str]] = {
        "price",
        "quantity",
        "monthly_total",
        "rows",
        "tier",
        "cheapest",
        "median",
        "prices",
        "unit_price",
        "monthly_cost",
    }

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the layouts.

        Args:
            logger (Optional[Logger]): The layouts logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.logger.debug("Price table layouts ready for %d tables.", len(self.TABLES))

    ############################
    # Internal Helpers Methods #
    ############################

    def _number(self, value: JsonValue) -> str:
        """Write a number without its trailing zeros.

        Args:
            value (JsonValue): The number, as dumped (a text for a decimal).

        Returns:
            str: The number, e.g. `0.104` for `0.104000000000`, the value as it is when it is not one.
        """
        if value is None:
            return ""
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            self.logger.debug("The value %r is not a number: shown as it is.", value)
            return str(value)
        return f"{number.normalize():f}"

    def _tier(self, row: CuratedRowValues) -> str:
        """Write the consumption range of a price.

        Args:
            row (CuratedRowValues): The price.

        Returns:
            str: Its start and end, an open end written as infinity, empty for the whole consumption.
        """
        start, end = self._number(row.get("tier_start")), self._number(row.get("tier_end"))
        if start in ("", "0") and not end:
            return ""
        return (start or "0") + "\u2013" + (end or "\u221e")

    ############################
    # Publicly Exposed Methods #
    ############################

    def cell(self, row: CuratedRowValues, field: str) -> str:
        """Write the text of a cell.

        Args:
            row (CuratedRowValues): The row, as dumped.
            field (str): The field of the column.

        Returns:
            str: The text: numbers without their trailing zeros, dates to the minute, lists by their length.
        """
        value = row.get(field)
        match field:
            case "tier":
                return self._tier(row)
            case _ if field in self.NUMBERS:
                return self._number(value)
            case "items" | "breakdown":
                return f"{len(value)} items" if isinstance(value, list) else ""
            case "valid_from" | "valid_to" | "fetched_at" | "computed_at":
                return str(value or "")[:16].replace("T", " ")
            case _:
                return "" if value is None else str(value)

    def describe(self, table: StorageTable, row: CuratedRowValues) -> str:
        """Name a row, for a confirmation or a status line.

        Args:
            table (StorageTable): Its table.
            row (CuratedRowValues): The row.

        Returns:
            str: Its key fields, joined.
        """
        return " \u00b7 ".join(str(row[name]) for name in self.KEYS[table] if row.get(name) not in (None, ""))

    def template(self, table: StorageTable, defaults: Optional[CuratedRowValues] = None) -> CuratedRowValues:
        """Get the values a new row starts from.

        Args:
            table (StorageTable): Its table.
            defaults (Optional[CuratedRowValues]): The values of the selection (e.g. the provider and the product
                of the selected service), over the table's.

        Returns:
            CuratedRowValues: The values.
        """
        values: CuratedRowValues = {**self.TEMPLATES[table], **(defaults or {})}
        self.logger.debug("New %s row starts from %d values.", table.value, len(values))
        return values

    def is_current(self, table: StorageTable, row: CuratedRowValues) -> bool:
        """Tell whether a row is current (not closed, or of a table without history).

        Args:
            table (StorageTable): Its table.
            row (CuratedRowValues): The row.

        Returns:
            bool: Whether it applies today.
        """
        return table not in self.HISTORY or row.get("valid_to") is None

    def is_crawled(self, table: StorageTable, row: CuratedRowValues) -> bool:
        """Tell whether a row of a table with history was written by a crawl.

        Args:
            table (StorageTable): Its table.
            row (CuratedRowValues): The row.

        Returns:
            bool: Whether it is a price or a free tier written by a crawl (deleting it closes it).
        """
        return table in self.HISTORY and row.get("origin", PriceOrigin.CRAWLER.value) == PriceOrigin.CRAWLER.value

from __future__ import annotations

# Standard Library Imports.
import json
import re
from datetime import date
from logging import Logger, getLogger
from typing import Callable, ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from scripts.research.regulation_paper.checks.pricing.tier_builder import TierBuilder
from scripts.research.regulation_paper.checks.pricing.tier_schedule import TierSchedule
from scripts.research.regulation_paper.checks.pricing.usd_rates import UsdRates
from scripts.research.regulation_paper.db.readers.price_reader import PriceReader
from scripts.research.regulation_paper.models.data.price_row import PriceRow
from scripts.research.regulation_paper.models.offers.offer_catalog import OfferCatalog
from scripts.research.regulation_paper.models.offers.offer_spec import OfferSpec

Point = Tuple[date, float]


class OfferPrices:
    """The price history of each provider's internet egress and object storage, in US dollars (`offers.yaml`).

    Attributes:
        FIRST_MONTH (ClassVar[date]): The first month of the series.
        COLUMNS (ClassVar[Dict[str, Callable[[PriceRow], str]]]): The columns a pattern of `match` may name, and
            `attributes` (every attribute, as JSON text), any other name is one attribute.
        reader (PriceReader): Reads the stored prices.
        catalog (OfferCatalog): The offers read.
        rates (UsdRates): Converts the prices to US dollars, at the latest exchange rate.
        tiers (TierBuilder): Turns an offer's rows into the tiers in force on a day.
        rows (Dict[str, List[PriceRow]]): The rows of each offer read, every version, by offer key.
        logger (Logger): The reader logger.

    Notes:
        The tiers follow the rules of `TierBuilder`, the offer's rate rule combining the prices of one tier. Free
        tiers are kept: a price list whose every tier is free gives a free offer.
    """

    FIRST_MONTH: ClassVar[date] = date(2015, 1, 1)
    COLUMNS: ClassVar[Dict[str, Callable[[PriceRow], str]]] = {
        "sku_key": lambda row: row.sku_key,
        "service": lambda row: row.service,
        "family": lambda row: row.family,
        "region": lambda row: row.region,
        "attributes": lambda row: json.dumps(row.attributes, ensure_ascii=False),
    }

    def __init__(self, reader: PriceReader, catalog: OfferCatalog, logger: Optional[Logger] = None) -> None:
        """Initialize the reader, without reading yet.

        Args:
            reader (PriceReader): Reads the stored prices.
            catalog (OfferCatalog): The offers read.
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.reader = reader
        self.catalog = catalog
        self.rates = UsdRates(reader, self.logger)
        self.tiers = TierBuilder(self.rates, self.logger)
        self.rows: Dict[str, List[PriceRow]] = {}

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, offer: OfferSpec) -> str:
        """Name an offer.

        Args:
            offer (OfferSpec): The offer.

        Returns:
            str: Its provider and label.
        """
        self.logger.debug("Name an offer.")
        return f"{offer.provider}|{offer.label}"

    def _value(self, row: PriceRow, name: str) -> str:
        """Read the column or attribute a pattern names.

        Args:
            row (PriceRow): The row.
            name (str): The column or attribute.

        Returns:
            str: Its value as text, empty when missing.
        """
        self.logger.debug("Read the column or attribute a pattern names (name=%s).", name)
        column = self.COLUMNS.get(name)
        if column is not None:
            return column(row)
        value = row.attributes.get(name)
        return "" if value is None else str(value)

    def _matches(self, offer: OfferSpec, row: PriceRow) -> bool:
        """Tell whether a row belongs to an offer.

        Args:
            offer (OfferSpec): The offer.
            row (PriceRow): The row.

        Returns:
            bool: Whether every pattern of the offer is found in the row.
        """
        self.logger.debug("Tell whether a row belongs to an offer.")
        return all(re.search(pattern, self._value(row, name), re.IGNORECASE) for name, pattern in offer.match.items())

    async def _read(self, offer: OfferSpec) -> List[PriceRow]:
        """Read the rows of an offer.

        Args:
            offer (OfferSpec): The offer.

        Returns:
            List[PriceRow]: Its rows, every version.

        Raises:
            DatabaseError: If the prices cannot be read.
        """
        self.logger.debug("Read the rows of an offer.")
        rows = await self.reader.history(offer.provider, offer.regions, offer.families, offer.services)
        kept = [row for row in rows if self._matches(offer, row)]
        self.logger.info("%s, %s: %d of %d rows kept.", offer.provider, offer.label, len(kept), len(rows))
        return kept

    ############################
    # Publicly Exposed Methods #
    ############################

    def egress_of(self, provider: str) -> Optional[OfferSpec]:
        """Get a provider's internet egress offer.

        Args:
            provider (str): The provider.

        Returns:
            Optional[OfferSpec]: Its first egress offer in `offers.yaml`, `None` without one.
        """
        self.logger.info("Get a provider's internet egress offer (provider=%s).", provider)
        return next((offer for offer in self.catalog.egress if offer.provider == provider), None)

    def storage_of(self, provider: str) -> Optional[OfferSpec]:
        """Get a provider's standard object storage offer.

        Args:
            provider (str): The provider.

        Returns:
            Optional[OfferSpec]: Its first storage offer in `offers.yaml`, `None` without one.
        """
        self.logger.info("Get a provider's standard object storage offer (provider=%s).", provider)
        return next((offer for offer in self.catalog.storage if offer.provider == provider), None)

    def schedule(self, offer: OfferSpec, day: date) -> TierSchedule:
        """Get the tiers of an offer in force on a day, in US dollars.

        Args:
            offer (OfferSpec): The offer.
            day (date): The day.

        Returns:
            TierSchedule: Its tiers (none before its first price read).
        """
        self.logger.info("Get the tiers of an offer in force on a day, in US dollars (day=%s).", day)
        return self.tiers.build(self.rows.get(self._key(offer), []), offer.rate, day)

    def months(self, first: date, last: date) -> List[date]:
        """List the first days of the months between two days.

        Args:
            first (date): The first day.
            last (date): The last day.

        Returns:
            List[date]: The first day of each month, from the month of `first` to that of `last`.
        """
        self.logger.info("List the first days of the months between two days (first=%s, last=%s).", first, last)
        months, month = [], date(first.year, first.month, 1)
        while month <= last:
            months.append(month)
            month = date(month.year + month.month // 12, month.month % 12 + 1, 1)
        return months

    def latest(self, offer: OfferSpec) -> Optional[Tuple[date, TierSchedule]]:
        """Get the latest tiers of an offer: today's, else those of the last month with a price.

        Args:
            offer (OfferSpec): The offer.

        Returns:
            Optional[Tuple[date, TierSchedule]]: The month and its tiers, `None` when the offer was never priced.
        """
        self.logger.info("Get the latest tiers of an offer: today's, else those of the last month with a price.")
        for month in reversed(self.months(self.FIRST_MONTH, date.today())):
            schedule = self.schedule(offer, month)
            if schedule.tiers:
                return month, schedule
        return None

    def latest_cost(self, offer: Optional[OfferSpec], quantity: float) -> Optional[float]:
        """Price a quantity of an offer at its latest tiers, its free allowance applied.

        Args:
            offer (Optional[OfferSpec]): The offer, if the provider has one.
            quantity (float): The quantity, in the offer's unit (GiB, or GiB-month).

        Returns:
            Optional[float]: US dollars, `None` without offer or price.
        """
        self.logger.info(
            "Price a quantity of an offer at its latest tiers, its free allowance applied (quantity=%s).", quantity
        )
        latest = self.latest(offer) if offer is not None else None
        if offer is None or latest is None:
            return None
        month, schedule = latest
        return schedule.cost(quantity, offer.free_gib(month))

    def export_cost(self, provider: str, volume: float) -> Optional[float]:
        """Price sending a volume once to the internet from a provider, at its latest egress tiers.

        Args:
            provider (str): The provider.
            volume (float): The volume, in GiB.

        Returns:
            Optional[float]: US dollars, free allowance applied, `None` without egress offer or price.
        """
        self.logger.info(
            "Price sending a volume once to the internet from a provider, at its latest egress tiers (provider=%s, "
            "volume=%s).",
            provider,
            volume,
        )
        return self.latest_cost(self.egress_of(provider), volume)

    def series(self, offer: OfferSpec, measure: Callable[[TierSchedule, date], float]) -> List[Point]:
        """Measure an offer every month since `FIRST_MONTH`.

        Args:
            offer (OfferSpec): The offer.
            measure (Callable[[TierSchedule, date], float]): What is drawn of the tiers in force on a month.

        Returns:
            List[Point]: The measure of each month with a price.
        """
        self.logger.info("Measure an offer every month since `FIRST_MONTH`.")
        points: List[Point] = []
        for month in self.months(self.FIRST_MONTH, date.today()):
            schedule = self.schedule(offer, month)
            if schedule.tiers:
                points.append((month, measure(schedule, month)))
        return points

    async def load(self) -> None:
        """Read the rows of every offer and the exchange rates they need, once.

        Raises:
            DatabaseError: If the prices or the exchange rates cannot be read.
        """
        self.logger.info("Read the rows of every offer and the exchange rates they need, once.")
        if self.rows:
            return
        for offer in [*self.catalog.egress, *self.catalog.storage]:
            self.rows[self._key(offer)] = await self._read(offer)
        currencies = {row.currency for rows in self.rows.values() for row in rows if row.currency}
        await self.rates.load(sorted(currencies))

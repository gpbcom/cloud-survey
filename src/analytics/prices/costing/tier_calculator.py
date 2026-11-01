from __future__ import annotations

# Standard Library Imports.
import re
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence

# First Party Imports.
from models.cloud.prices.stored.stored_price import StoredPrice


class TierCalculator:
    """Cost a monthly quantity over the volume tiers of a priced item (free tiers, minimum quantity included).

    Attributes:
        TIER_SEGMENT (ClassVar[re.Pattern[str]]): The last segment of a `sku_key`, holding its tier (after the last
            `/`, else the last `.`), the same rule as `PriceAnalysisQueries.GROUP_KEY`.
        logger (Logger): The calculator logger.

    Notes:
        - A tier prices the units from `tier_start` (0 when empty) to `tier_end` (no end when empty), per
          normalized unit (`price / unit_factor`). The quantity is spread over the tiers in order.
        - A tier of price 0 is a free usage tier: without free tiers, its units are priced at the first paid tier.
        - A minimum quantity (`minimum_quantity`) raises the quantity billed.
        - Two tiers starting at the same quantity are one tier: the first (the cheapest listed first) is kept.
    """

    TIER_SEGMENT: ClassVar[re.Pattern[str]] = re.compile(r"/[^/]*$")

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the calculator.

        Args:
            logger (Optional[Logger]): The calculator logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.logger.debug("Tier calculator ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _tiers(self, prices: Sequence[StoredPrice]) -> List[StoredPrice]:
        """Keep the usable tiers, ordered, one per starting quantity.

        Args:
            prices (Sequence[StoredPrice]): The tiers of an item.

        Returns:
            List[StoredPrice]: The tiers with a price and a unit factor, from the first.
        """
        usable = [price for price in prices if price.price is not None and price.unit_factor > 0]
        ordered = sorted(usable, key=lambda price: price.tier_start or Decimal(0))
        kept: List[StoredPrice] = []
        starts: List[Decimal] = []
        for price in ordered:
            start = price.tier_start or Decimal(0)
            if start in starts:
                self.logger.debug("Tier %s starts like another one: left out.", price.sku_key)
                continue
            starts.append(start)
            kept.append(price)
        return kept

    ############################
    # Publicly Exposed Methods #
    ############################

    def group(self, sku_key: str) -> str:
        """Give the tier group of a `sku_key`: the key without its last segment.

        Args:
            sku_key (str): The key of a price.

        Returns:
            str: Its group, e.g. `ABC.JRTCKXETXF` for `ABC.JRTCKXETXF.6YS6EN2CT7` or `cloud/x/1` for `cloud/x/1/1025`.
        """
        if "/" in sku_key:
            return self.TIER_SEGMENT.sub("", sku_key)
        return sku_key.rsplit(".", 1)[0]

    def cost(self, prices: Sequence[StoredPrice], quantity: Decimal, free_tiers: bool = True) -> Optional[Decimal]:
        """Cost a monthly quantity over the tiers of an item.

        Args:
            prices (Sequence[StoredPrice]): Its tiers (a single price when it has none).
            quantity (Decimal): The quantity, in their unit.
            free_tiers (bool): Whether the free tiers apply.

        Returns:
            Optional[Decimal]: The cost in their currency, `None` when no tier has a price.
        """
        tiers = self._tiers(prices)
        if not tiers:
            self.logger.warning("No priced tier to cost %s units.", quantity)
            return None
        minimum = max((tier.minimum_quantity or Decimal(0) for tier in tiers), default=Decimal(0))
        billed = max(quantity, minimum)
        paid = next((tier.price / tier.unit_factor for tier in tiers if tier.price), Decimal(0))
        total = Decimal(0)
        for tier in tiers:
            start = tier.tier_start or Decimal(0)
            end = tier.tier_end if tier.tier_end is not None else billed
            used = max(Decimal(0), min(billed, end) - start)
            rate = (tier.price or Decimal(0)) / tier.unit_factor
            if rate == 0 and not free_tiers:
                rate = paid
            total += used * rate
        if billed != quantity:
            self.logger.info("Quantity %s raised to the minimum %s.", quantity, billed)
        self.logger.debug("%s units costed over %d tiers: %s.", billed, len(tiers), total)
        return total

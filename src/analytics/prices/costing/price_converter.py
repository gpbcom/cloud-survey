from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Optional, Sequence

# First Party Imports.
from analytics.markets.stocks.fx_converter import FxConverter
from models.markets.values.fx_rate import FxRate


class PriceConverter:
    """Convert prices between currencies at the latest exchange rates stored.

    Attributes:
        PLACES (ClassVar[Decimal]): The precision of a converted price.
        fx (FxConverter): The exchange rates (FRED series, through the dollar).
        logger (Logger): The converter logger.

    Notes:
        The exchange rates are daily and may stop days before today: a price is converted on the latest day both
        currencies have a rate, not today (`FxConverter` refuses a rate older than its staleness limit).
    """

    PLACES: ClassVar[Decimal] = Decimal("0.0000000001")

    def __init__(self, rates: Sequence[FxRate], logger: Optional[Logger] = None) -> None:
        """Initialize the converter.

        Args:
            rates (Sequence[FxRate]): The stored exchange rates.
            logger (Optional[Logger]): The converter logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.fx = FxConverter(rates)
        if not rates:
            self.logger.warning("No exchange rate stored: only prices in the same currency are compared.")
        self.logger.debug("Price converter ready with %d rates.", len(rates))

    ############################
    # Internal Helpers Methods #
    ############################

    def _day(self, source: str, target: str) -> Optional[date]:
        """Find the latest day both currencies have a rate.

        Args:
            source (str): The currency of the price.
            target (str): The currency wanted.

        Returns:
            Optional[date]: The day, `None` when a currency has no rate.
        """
        days = [self.fx.days.get(currency) for currency in (source, target) if currency != FxConverter.PIVOT]
        if any(not listed for listed in days):
            self.logger.warning("No exchange rate between %s and %s.", source, target)
            return None
        latest = [listed[-1] for listed in days if listed]
        return min(latest) if latest else date.today()

    ############################
    # Publicly Exposed Methods #
    ############################

    def convert(self, amount: Decimal, source: Optional[str], target: str) -> Optional[Decimal]:
        """Convert a price to a currency.

        Args:
            amount (Decimal): The price.
            source (Optional[str]): Its currency, `None` when unknown (taken as the target currency).
            target (str): The currency wanted.

        Returns:
            Optional[Decimal]: The converted price, `None` when a rate is missing.
        """
        if source is None or source == target:
            return amount
        day = self._day(source, target)
        if day is None:
            return None
        value = self.fx.convert(float(amount), source, target, day)
        if value is None:
            self.logger.error("No rate between %s and %s on %s.", source, target, day)
            return None
        return Decimal(str(value)).quantize(self.PLACES)

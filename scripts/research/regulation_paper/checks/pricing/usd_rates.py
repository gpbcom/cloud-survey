from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, Optional, Sequence

# First Party Imports.
from scripts.research.regulation_paper.db.readers.price_reader import PriceReader


class UsdRates:
    """Convert prices to US dollars at the latest exchange rate.

    Attributes:
        USD (ClassVar[str]): The US dollar's code, never converted.
        reader (PriceReader): Reads the exchange rates.
        rates (Dict[str, float]): For each currency read, its latest dollars per unit.
        logger (Logger): The converter logger.

    Notes:
        One rate per currency, the latest, so a price series moves with the price list, not with the currency. A
        price without currency is taken as US dollars.
    """

    USD: ClassVar[str] = "USD"

    def __init__(self, reader: PriceReader, logger: Optional[Logger] = None) -> None:
        """Initialize the converter, without reading yet.

        Args:
            reader (PriceReader): Reads the exchange rates.
            logger (Optional[Logger]): The converter logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.reader = reader
        self.rates: Dict[str, float] = {}

    ############################
    # Publicly Exposed Methods #
    ############################

    async def load(self, currencies: Sequence[str]) -> None:
        """Read the rates of the currencies not read yet.

        Args:
            currencies (Sequence[str]): The currencies the prices use.

        Raises:
            DatabaseError: If the rates cannot be read.
        """
        self.logger.info("Read the rates of the currencies not read yet (currencies=%d).", len(currencies))
        missing = sorted({currency for currency in currencies if currency != self.USD} - set(self.rates))
        if not missing:
            return
        self.rates.update({rate.currency: rate.usd_per_unit for rate in await self.reader.usd_rates(missing)})
        unknown = [currency for currency in missing if currency not in self.rates]
        if unknown:
            self.logger.warning("No exchange rate for %s: their prices are left out.", ", ".join(unknown))

    def usd(self, amount: float, currency: Optional[str]) -> Optional[float]:
        """Convert an amount to US dollars.

        Args:
            amount (float): The amount.
            currency (Optional[str]): Its currency, US dollars when `None`.

        Returns:
            Optional[float]: The amount in US dollars, `None` without rate for the currency.
        """
        self.logger.info("Convert an amount to US dollars (amount=%s, currency=%s).", amount, currency)
        if currency is None or currency == self.USD:
            return amount
        rate = self.rates.get(currency)
        return None if rate is None else amount * rate

# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.repositories.markets.internals.fx.fx_rate_key import FxRateKey
from storage.repositories.markets.internals.stocks.stock_price_key import StockPriceKey


class StockPriceValues(StockPriceKey, FxRateKey):
    """The columns of a `stock_prices` row.

    Attributes:
        close (float): The closing price.
        volume (Optional[int]): The shares traded, `None` when unknown.
        source_url (Optional[str]): The address of the price, `None` when unknown.

    Notes:
        - Its currency and day are those of an exchange rate key, hence `FxRateKey` among its bases.
    """

    close: float
    volume: Optional[int]
    source_url: Optional[str]

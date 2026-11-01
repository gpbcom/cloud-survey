# Standard Library Imports.
from datetime import date

# First Party Imports.
from storage.internals.sources.source_values import SourceValues


class StockPriceKey(SourceValues):
    """The key of a `stock_prices` row: its listing, day and source.

    Attributes:
        listing (str): The listing, e.g. `NASDAQ:MSFT`.
        day (date): The trading day.
    """

    listing: str
    day: date

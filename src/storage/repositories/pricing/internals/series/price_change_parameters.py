# Standard Library Imports.
from datetime import date
from typing import TypedDict


class PriceChangeParameters(TypedDict):
    """The parameters of the price changes series.

    Attributes:
        since (date): The first month end read.

    Notes:
        - The other price series read from a month end too: their parameters derive from it.
    """

    since: date

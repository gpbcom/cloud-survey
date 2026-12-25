# Standard Library Imports.
from datetime import date
from typing import TypedDict


class FxRateKey(TypedDict):
    """The key of an `fx_rates` row: its currency and day.

    Attributes:
        currency (str): The three-letter currency code, e.g. `EUR`.
        day (date): The day.
    """

    currency: str
    day: date

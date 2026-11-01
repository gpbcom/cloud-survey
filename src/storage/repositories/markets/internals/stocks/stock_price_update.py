# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class StockPriceUpdate(TypedDict):
    """The columns an upsert of stock prices replaces.

    Attributes:
        close (ColumnElement[float]): The closing price of the row written.
        volume (ColumnElement[int]): The volume of the row written.
        currency (ColumnElement[str]): The currency of the row written.
        source_url (ColumnElement[str]): The address of the row written.
        fetched_at (ColumnElement[datetime]): The time of the write (`now()`).
    """

    close: ColumnElement[float]
    volume: ColumnElement[int]
    currency: ColumnElement[str]
    source_url: ColumnElement[str]
    fetched_at: ColumnElement[datetime]

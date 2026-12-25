# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class FxRateUpdate(TypedDict):
    """The columns an upsert of exchange rates replaces.

    Attributes:
        usd_per_unit (ColumnElement[float]): The rate of the row written.
        source (ColumnElement[str]): The source of the row written.
        fetched_at (ColumnElement[datetime]): The time of the write (`now()`).
    """

    usd_per_unit: ColumnElement[float]
    source: ColumnElement[str]
    fetched_at: ColumnElement[datetime]

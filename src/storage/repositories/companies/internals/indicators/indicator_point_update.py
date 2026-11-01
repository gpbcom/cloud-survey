# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class IndicatorPointUpdate(TypedDict):
    """The columns an upsert of indicator points replaces.

    Attributes:
        value (ColumnElement[float]): The value of the row written.
        unit (ColumnElement[str]): The unit of the row written.
        currency (ColumnElement[str]): The currency of the row written.
        value_usd (ColumnElement[float]): The value in US dollars of the row written.
        inputs (ColumnElement[str]): The inputs of the row written.
        computed_at (ColumnElement[datetime]): The time of the computation (`now()`).
    """

    value: ColumnElement[float]
    unit: ColumnElement[str]
    currency: ColumnElement[str]
    value_usd: ColumnElement[float]
    inputs: ColumnElement[str]
    computed_at: ColumnElement[datetime]

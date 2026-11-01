# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class MeasureUpdate(TypedDict):
    """The columns an upsert of provider metrics replaces.

    Attributes:
        value (ColumnElement[float]): The value of the row written.
        source_url (ColumnElement[str]): The address of the row written.
        fetched_at (ColumnElement[datetime]): The time of the write (`now()`).
    """

    value: ColumnElement[float]
    source_url: ColumnElement[str]
    fetched_at: ColumnElement[datetime]

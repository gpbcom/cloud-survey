# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class PatentWindowUpdate(TypedDict):
    """The columns an upsert of search windows replaces.

    Attributes:
        expected (ColumnElement[int]): The publications announced by the last search.
        fetched (ColumnElement[int]): The publications read by the last search.
        status (ColumnElement[str]): The outcome of the last search.
        searched_at (ColumnElement[datetime]): The time of the last search (`now()`).
    """

    expected: ColumnElement[int]
    fetched: ColumnElement[int]
    status: ColumnElement[str]
    searched_at: ColumnElement[datetime]

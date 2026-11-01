# Standard Library Imports.
from datetime import date, datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class PatentUpdate(TypedDict):
    """The columns an upsert of searched publications replaces.

    Attributes:
        title (ColumnElement[str]): The title kept.
        assignee (ColumnElement[str]): The assignee kept.
        priority_date (ColumnElement[date]): The priority day kept.
        filing_date (ColumnElement[date]): The filing day kept.
        publication_date (ColumnElement[date]): The publication day kept.
        grant_date (ColumnElement[date]): The grant day kept.
        fetched_at (ColumnElement[datetime]): The time of the write (`now()`).
    """

    title: ColumnElement[str]
    assignee: ColumnElement[str]
    priority_date: ColumnElement[date]
    filing_date: ColumnElement[date]
    publication_date: ColumnElement[date]
    grant_date: ColumnElement[date]
    fetched_at: ColumnElement[datetime]

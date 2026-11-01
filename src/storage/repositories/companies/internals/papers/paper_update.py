# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class PaperUpdate(TypedDict):
    """The columns an upsert of papers replaces.

    Attributes:
        doi (ColumnElement[str]): The DOI of the row written.
        title (ColumnElement[str]): The title of the row written.
        cited_by_count (ColumnElement[int]): The citations of the row written.
        fwci (ColumnElement[float]): The impact of the row written.
        is_oa (ColumnElement[bool]): The open access of the row written.
        topic (ColumnElement[str]): The topic of the row written.
        venue (ColumnElement[str]): The venue of the row written.
        fetched_at (ColumnElement[datetime]): The time of the write (`now()`).
    """

    doi: ColumnElement[str]
    title: ColumnElement[str]
    cited_by_count: ColumnElement[int]
    fwci: ColumnElement[float]
    is_oa: ColumnElement[bool]
    topic: ColumnElement[str]
    venue: ColumnElement[str]
    fetched_at: ColumnElement[datetime]

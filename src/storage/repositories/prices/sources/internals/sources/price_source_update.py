# Standard Library Imports.
from datetime import datetime
from typing import Optional, TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class PriceSourceUpdate(TypedDict):
    """The columns of a price source read again.

    Attributes:
        version (ColumnElement[Optional[str]]): Its version.
        etag (ColumnElement[Optional[str]]): Its ETag.
        last_modified (ColumnElement[Optional[str]]): Its Last-Modified.
        rows (ColumnElement[int]): The prices it gave.
        status (ColumnElement[str]): The outcome of the last read.
        fetched_at (ColumnElement[datetime]): When it was read (`now()`).
    """

    version: ColumnElement[Optional[str]]
    etag: ColumnElement[Optional[str]]
    last_modified: ColumnElement[Optional[str]]
    rows: ColumnElement[int]
    status: ColumnElement[str]
    fetched_at: ColumnElement[datetime]

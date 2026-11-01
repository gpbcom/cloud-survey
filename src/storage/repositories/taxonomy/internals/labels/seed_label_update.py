# Standard Library Imports.
from datetime import datetime
from typing import Optional, TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class SeedLabelUpdate(TypedDict):
    """The columns of a stored label the label seed sets, the values a person set kept.

    Attributes:
        name_en (ColumnElement[Optional[str]]): Its English name.
        name_key (ColumnElement[Optional[str]]): The normalized key of its English name.
        name_source (ColumnElement[Optional[str]]): What gave its English name.
        status (ColumnElement[str]): Its status.
        status_source (ColumnElement[Optional[str]]): What gave its status.
        translated_at (ColumnElement[datetime]): When it was translated (`now()`).
    """

    name_en: ColumnElement[Optional[str]]
    name_key: ColumnElement[Optional[str]]
    name_source: ColumnElement[Optional[str]]
    status: ColumnElement[str]
    status_source: ColumnElement[Optional[str]]
    translated_at: ColumnElement[datetime]

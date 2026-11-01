# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class PaperLinkUpdate(TypedDict):
    """The columns an upsert of paper company links replaces.

    Attributes:
        linked_at (ColumnElement[datetime]): The time the link was found again (`now()`).
    """

    linked_at: ColumnElement[datetime]

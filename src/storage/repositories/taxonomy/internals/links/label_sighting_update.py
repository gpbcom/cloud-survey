# Standard Library Imports.
from datetime import datetime
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class LabelSightingUpdate(TypedDict):
    """The columns of a label sighting seen again.

    Attributes:
        last_seen_at (ColumnElement[datetime]): When the label was last seen (`now()`).
    """

    last_seen_at: ColumnElement[datetime]

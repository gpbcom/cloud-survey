# Standard Library Imports.
from typing import TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class RevisionUpdate(TypedDict):
    """The revision column of a changed row (the taxonomy state, a dataset), set by an SQL expression.

    Attributes:
        revision (ColumnElement[int]): The new revision (the stored one plus one, or the next value of a sequence).
    """

    revision: ColumnElement[int]

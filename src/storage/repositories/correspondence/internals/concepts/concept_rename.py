# Standard Library Imports.
from datetime import datetime
from typing import NotRequired

# Third Party Imports.
from sqlalchemy import ColumnElement

# First Party Imports.
from storage.internals.names.name_key import NameKey


class ConceptRename(NameKey):
    """The columns of a concept renamed by hand.

    Attributes:
        edited (bool): Whether a person changed it (always true).
        updated_at (ColumnElement[datetime]): When it was changed (`now()`).
        description (NotRequired[str]): Its new description, given only when it changes.
    """

    edited: bool
    updated_at: ColumnElement[datetime]
    description: NotRequired[str]

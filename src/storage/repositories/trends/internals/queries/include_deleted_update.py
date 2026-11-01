# Standard Library Imports.
from typing import TypedDict


class IncludeDeletedUpdate(TypedDict):
    """The change of a query telling whether the deleted items are read.

    Attributes:
        include_deleted (bool): Whether the deleted items are read.
    """

    include_deleted: bool

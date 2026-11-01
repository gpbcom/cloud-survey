# Standard Library Imports.
from typing import TypedDict


class IdKey(TypedDict):
    """The key of a row identified by a number.

    Attributes:
        id (int): The row identifier.
    """

    id: int

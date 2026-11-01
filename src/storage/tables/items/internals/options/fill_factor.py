# Standard Library Imports.
from typing import TypedDict


class FillFactor(TypedDict):
    """The storage parameters of an items table.

    Attributes:
        fillfactor (int): The percentage of a page filled by the inserts (room left for the updates).
    """

    fillfactor: int

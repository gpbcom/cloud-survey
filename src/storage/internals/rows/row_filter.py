# Standard Library Imports.
from typing import TypedDict


class RowFilter(TypedDict):
    """The values kept of some columns of a listing, by column: a list per column, an empty one keeping every row.

    Notes:
        - It declares no column: each listing's filter is a TypedDict of its own, which a row store takes as a
          `RowFilter` (a TypedDict with more keys still is one).
    """

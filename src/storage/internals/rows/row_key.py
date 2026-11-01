# Standard Library Imports.
from typing import TypedDict


class RowKey(TypedDict):
    """The value of some columns of a row, by column: its primary key, or the columns written beside a model.

    Notes:
        - It declares no column: each table's key is a TypedDict of its own, which a row store takes as a `RowKey`
          (a TypedDict with more keys still is one).
    """

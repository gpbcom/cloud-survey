# Standard Library Imports.
from typing import TypedDict

# First Party Imports.
from storage.tables.items.internals.options.fill_factor import FillFactor


class TableStorage(TypedDict):
    """The PostgreSQL options of an items table.

    Attributes:
        postgresql_with (FillFactor): Its storage parameters (`WITH (...)`).
    """

    postgresql_with: FillFactor

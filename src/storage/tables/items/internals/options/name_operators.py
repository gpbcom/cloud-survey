# Standard Library Imports.
from typing import TypedDict


class NameOperators(TypedDict):
    """The operator class of the name column of an index.

    Attributes:
        name (str): The operator class (e.g. `gin_trgm_ops`).
    """

    name: str

# Standard Library Imports.
from typing import TypedDict


class NameKey(TypedDict):
    """A name column: the key of a usage profile, and the name of the rows that have one.

    Attributes:
        name (str): The name.
    """

    name: str

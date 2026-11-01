# Standard Library Imports.
from typing import TypedDict


class SearchOperators(TypedDict):
    """The operator class of the search expression of an index.

    Attributes:
        search (str): The operator class of the name and publisher expression.
    """

    search: str

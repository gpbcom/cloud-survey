# Standard Library Imports.
from typing import TypedDict


class ReferenceKey(TypedDict):
    """The key of a stored reference cost.

    Attributes:
        reference_key (str): Its identifier.
    """

    reference_key: str

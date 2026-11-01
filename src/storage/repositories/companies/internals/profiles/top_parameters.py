# Standard Library Imports.
from typing import TypedDict


class TopParameters(TypedDict):
    """The parameters of the statements deriving the patent profiles.

    Attributes:
        top (int): The most frequent classes, inventors or countries kept per profile.
    """

    top: int

# Standard Library Imports.
from typing import List, TypedDict


class ProfileFilter(TypedDict):
    """The filter of a listing of the price quotes.

    Attributes:
        profile (List[str]): The usage profiles kept, every one when empty.
    """

    profile: List[str]

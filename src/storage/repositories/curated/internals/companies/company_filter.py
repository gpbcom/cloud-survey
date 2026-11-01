# Standard Library Imports.
from typing import List, TypedDict


class CompanyFilter(TypedDict):
    """The companies kept by a listing.

    Attributes:
        company (List[str]): The companies kept, every one when empty.
    """

    company: List[str]

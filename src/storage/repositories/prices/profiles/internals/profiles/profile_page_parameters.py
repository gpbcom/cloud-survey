# Standard Library Imports.
from typing import Optional, TypedDict


class ProfilePageParameters(TypedDict):
    """The parameters of a page of the listed usage profiles.

    Attributes:
        offset (int): The profiles skipped.
        limit (Optional[int]): The most profiles returned, every one when `None`.
    """

    offset: int
    limit: Optional[int]

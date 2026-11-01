# Standard Library Imports.
from typing import List, TypedDict


class PriceSourceFilter(TypedDict):
    """The filter of a listing of the price sources.

    Attributes:
        provider (List[str]): The providers kept, every one when empty.
    """

    provider: List[str]

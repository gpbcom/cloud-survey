# Standard Library Imports.
from typing import List, TypedDict


class IdsParameters(TypedDict):
    """The parameters of a query over some catalogue products.

    Attributes:
        ids (List[int]): The products.
    """

    ids: List[int]

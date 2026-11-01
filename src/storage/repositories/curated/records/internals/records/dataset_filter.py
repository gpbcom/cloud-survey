# Standard Library Imports.
from typing import List, TypedDict


class DatasetFilter(TypedDict):
    """The datasets kept by a listing of the curated records.

    Attributes:
        dataset (List[str]): The datasets kept, every one when empty.
    """

    dataset: List[str]

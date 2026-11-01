# Standard Library Imports.
from typing import TypedDict


class DatasetKey(TypedDict):
    """The key of a row of one dataset: a curated bundle file's state.

    Attributes:
        dataset (str): The dataset, as stored.
    """

    dataset: str

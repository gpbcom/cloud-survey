# Standard Library Imports.
from typing import TypedDict


class MergeBinding(TypedDict):
    """A merge of the label seed: a label made the same as another.

    Attributes:
        source_id (int): The label merged.
        target_id (int): The label it is the same as.
    """

    source_id: int
    target_id: int

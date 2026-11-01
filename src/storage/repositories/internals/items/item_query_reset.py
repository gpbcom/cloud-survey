# Standard Library Imports.
from typing import List, NotRequired, TypedDict


class ItemQueryReset(TypedDict):
    """The filters of an item query reset before counting by them.

    Attributes:
        service_categories (NotRequired[List[str]]): The taxonomy filter, emptied before counting by category.
        source_labels (NotRequired[List[int]]): The source label filter, emptied before counting by label.
    """

    service_categories: NotRequired[List[str]]
    source_labels: NotRequired[List[int]]

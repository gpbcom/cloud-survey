# Standard Library Imports.
from typing import List, TypedDict


class ServiceCategoriesUpdate(TypedDict):
    """The new taxonomy categories of a stored item, for a batched update.

    Attributes:
        row_id (int): The identifier of the item.
        new_service_categories (List[str]): Its new taxonomy categories.
        new_service_domains (List[str]): Its new taxonomy domains.
    """

    row_id: int
    new_service_categories: List[str]
    new_service_domains: List[str]

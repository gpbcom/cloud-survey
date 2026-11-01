# Standard Library Imports.
from typing import List, Optional

# First Party Imports.
from storage.repositories.internals.items.service_categories_update import ServiceCategoriesUpdate


class CategorizationUpdate(ServiceCategoriesUpdate):
    """The new categorization of a stored item categorized again, for a batched update.

    Attributes:
        new_source_label_ids (List[int]): The identifiers of its source labels.
        new_categories_source (str): What gave it its categories (a `CategorySource` value).
        new_categories_fingerprint (Optional[bytes]): The content fingerprint the language model categorized.
        new_categories (List[str]): Its audiences (`SoftwareCategory` values).
    """

    new_source_label_ids: List[int]
    new_categories_source: str
    new_categories_fingerprint: Optional[bytes]
    new_categories: List[str]

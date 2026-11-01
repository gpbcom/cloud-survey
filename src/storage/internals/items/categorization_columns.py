# Standard Library Imports.
from typing import List, Optional, TypedDict


class CategorizationColumns(TypedDict):
    """The categorization columns of an item (product or software) about to be written.

    Attributes:
        source_label_ids (List[int]): The identifiers of its source labels.
        service_categories (List[str]): Its taxonomy categories.
        service_domains (List[str]): Its taxonomy domains.
        categories_source (str): What gave it its categories (a `CategorySource` value).
        categories_fingerprint (Optional[bytes]): The content fingerprint the language model categorized, if it did.
    """

    source_label_ids: List[int]
    service_categories: List[str]
    service_domains: List[str]
    categories_source: str
    categories_fingerprint: Optional[bytes]

# Standard Library Imports.
from typing import Dict, NotRequired, TypedDict


class SoftwareFacetCounts(TypedDict):
    """The counts of the software matching a query, by facet, as validated into `SoftwareFacets`.

    Attributes:
        total (int): The number of matching software.
        by_provider (Dict[str, int]): The matching software of each cloud provider.
        by_delivery (Dict[str, int]): The matching software delivered each way.
        by_category (Dict[str, int]): The matching software meant for each audience.
        by_domain (Dict[str, int]): The matching software of each taxonomy domain.
        by_domain_and_category (Dict[str, Dict[str, int]]): The matching software of each taxonomy domain meant for each
            audience.
        by_publisher (NotRequired[Dict[str, int]]): The matching software of the most frequent publishers, given only
            when asked.
    """

    total: int
    by_provider: Dict[str, int]
    by_delivery: Dict[str, int]
    by_category: Dict[str, int]
    by_domain: Dict[str, int]
    by_domain_and_category: Dict[str, Dict[str, int]]
    by_publisher: NotRequired[Dict[str, int]]

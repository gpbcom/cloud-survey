# Standard Library Imports.
from typing import List, TypedDict


class CrawlerFilter(TypedDict):
    """The crawlers kept by a listing of the product launches.

    Attributes:
        crawler (List[str]): The crawlers kept, every one when empty.
    """

    crawler: List[str]

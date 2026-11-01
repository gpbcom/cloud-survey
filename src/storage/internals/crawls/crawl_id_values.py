# Standard Library Imports.
from typing import TypedDict


class CrawlIdValues(TypedDict):
    """A crawl identifier: the one given to a created crawl summary, and the crawl that wrote a row.

    Attributes:
        crawl_id (int): The identifier of the crawl.
    """

    crawl_id: int

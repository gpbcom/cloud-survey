# Standard Library Imports.
from datetime import datetime
from typing import Dict

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from storage.internals.crawls.crawl_id_values import CrawlIdValues


class ItemVersionValues(CrawlIdValues):
    """A version row of an item: its content as a crawl found it.

    Attributes:
        item_id (int): The item.
        recorded_at (datetime): When the crawl found it.
        fingerprint (bytes): The hash of its content fields.
        content (Dict[str, JsonValue]): Its content fields, as JSON.
    """

    item_id: int
    recorded_at: datetime
    fingerprint: bytes
    content: Dict[str, JsonValue]

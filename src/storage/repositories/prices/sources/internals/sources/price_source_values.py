# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.repositories.prices.sources.internals.sources.price_source_key import PriceSourceKey


class PriceSourceValues(PriceSourceKey):
    """The values of a `price_sources` row, its read date left to the database.

    Attributes:
        version (Optional[str]): Its version.
        etag (Optional[str]): Its ETag.
        last_modified (Optional[str]): Its Last-Modified.
        rows (int): The prices it gave.
        status (str): The outcome of the last read (a `PriceSourceStatus` value).
    """

    version: Optional[str]
    etag: Optional[str]
    last_modified: Optional[str]
    rows: int
    status: str

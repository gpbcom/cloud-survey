# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.prices.internals.sources.price_source_filter import PriceSourceFilter


class PriceLinkFilter(PriceSourceFilter):
    """The filter of a listing of the price links.

    Attributes:
        product_id (List[int]): The products kept, every one when empty.
    """

    product_id: List[int]

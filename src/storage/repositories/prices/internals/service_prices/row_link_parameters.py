# Standard Library Imports.
from typing import List, NotRequired

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class RowLinkParameters(ProviderParameters):
    """The parameters of the linking of the prices of a provider to products by their row.

    Attributes:
        origin (str): The origin of the prices linked (a `PriceOrigin` value).
        patterns (NotRequired[List[str]]): The regular expressions, in order, given with their `products`.
        products (NotRequired[List[int]]): The product of each regular expression.
    """

    origin: str
    patterns: NotRequired[List[str]]
    products: NotRequired[List[int]]

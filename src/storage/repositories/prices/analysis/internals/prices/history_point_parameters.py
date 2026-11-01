# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class HistoryPointParameters(ProviderParameters):
    """The parameters of the price history of some dimensions of a provider.

    Attributes:
        keys (List[str]): The `sku_key` of each dimension.
    """

    keys: List[str]

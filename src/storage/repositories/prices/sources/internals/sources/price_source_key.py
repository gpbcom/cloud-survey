# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class PriceSourceKey(ProviderParameters):
    """The key of a price source.

    Attributes:
        source_key (str): The source, its URL or offer code.
    """

    source_key: str

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class MarkerParameters(ProviderParameters):
    """The parameters of the products of a provider priced by a crawl.

    Attributes:
        marker (str): The text the source of a curated statement holds.
    """

    marker: str

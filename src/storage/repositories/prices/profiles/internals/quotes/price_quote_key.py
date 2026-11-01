# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class PriceQuoteKey(ProviderParameters):
    """The key of a price quote.

    Attributes:
        profile (str): The usage profile.
        region (str): The region priced.
        options (str): The options of the costing, as a key.
    """

    profile: str
    region: str
    options: str

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class TierGroupParameters(ProviderParameters):
    """The parameters of the tiers of a price.

    Attributes:
        service (str): The service of the item.
        region (str): Its region.
        group (str): Its tier group (its `sku_key` without the tier).
    """

    service: str
    region: str
    group: str

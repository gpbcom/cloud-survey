# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters
from storage.repositories.pricing.internals.series.price_change_parameters import PriceChangeParameters


class EgressPriceParameters(PriceChangeParameters, ProviderParameters):
    """The parameters of the egress price series of a provider.

    Attributes:
        services (List[str]): The service name patterns of its egress rows.
        attributes (List[str]): The attributes its egress rows must match, in the order of the patterns.
        patterns (List[str]): The pattern each attribute must match, in the order of the attributes.
    """

    services: List[str]
    attributes: List[str]
    patterns: List[str]

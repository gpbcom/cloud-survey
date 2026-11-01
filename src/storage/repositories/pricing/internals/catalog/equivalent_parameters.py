# First Party Imports.
from storage.repositories.prices.analysis.internals.products.ids_parameters import IdsParameters
from storage.repositories.pricing.internals.catalog.provider_scope_parameters import ProviderScopeParameters


class EquivalentParameters(IdsParameters, ProviderScopeParameters):
    """The parameters of the equivalent services of some services at other providers.

    Attributes:
        partial (bool): Whether the partial correspondences count too.
    """

    partial: bool

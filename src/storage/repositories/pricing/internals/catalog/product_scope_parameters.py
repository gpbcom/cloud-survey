# First Party Imports.
from storage.repositories.pricing.internals.catalog.provider_scope_parameters import ProviderScopeParameters


class ProductScopeParameters(ProviderScopeParameters):
    """The parameters of the priced services of some providers in a category.

    Attributes:
        category (str): The taxonomy category, every category when empty.
        limit (int): The most services listed per provider.
    """

    category: str
    limit: int

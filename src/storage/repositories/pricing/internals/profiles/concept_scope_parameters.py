# First Party Imports.
from storage.repositories.pricing.internals.catalog.provider_scope_parameters import ProviderScopeParameters


class ConceptScopeParameters(ProviderScopeParameters):
    """The parameters of the products of a concept at some providers.

    Attributes:
        concept (str): The concept's name (its case ignored).
    """

    concept: str

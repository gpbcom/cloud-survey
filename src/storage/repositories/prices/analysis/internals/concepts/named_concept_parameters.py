# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class NamedConceptParameters(ProviderParameters):
    """The parameters of the products of a provider in a named concept.

    Attributes:
        concept (str): The concept name.
    """

    concept: str

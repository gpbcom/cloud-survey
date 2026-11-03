# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class ProductNameParameters(ProviderParameters):
    """The parameters finding a catalogue service of a provider by its name.

    Attributes:
        product (str): The service's name.
    """

    product: str

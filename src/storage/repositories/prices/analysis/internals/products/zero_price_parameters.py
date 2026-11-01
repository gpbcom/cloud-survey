# First Party Imports.
from storage.repositories.prices.analysis.internals.products.ids_parameters import IdsParameters


class ZeroPriceParameters(IdsParameters):
    """The parameters of the prices of 0 of some products.

    Attributes:
        fragment (str): The fragment of the source of a curated statement.
    """

    fragment: str

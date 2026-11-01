# First Party Imports.
from storage.repositories.prices.analysis.internals.products.ids_parameters import IdsParameters


class DimensionParameters(IdsParameters):
    """The parameters of the priced dimensions of a product.

    Attributes:
        limit (int): The most dimensions listed.
    """

    limit: int

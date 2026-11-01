# First Party Imports.
from storage.repositories.prices.analysis.internals.products.ids_parameters import IdsParameters


class UnitSampleParameters(IdsParameters):
    """The parameters of a sample of the current prices of some services.

    Attributes:
        on_demand (bool): Whether only the on-demand prices are read.
        sample (int): The most prices read per priced service of a product (per link, and among its own rows).
    """

    on_demand: bool
    sample: int

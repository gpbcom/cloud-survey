# First Party Imports.
from storage.internals.sources.source_values import SourceValues
from storage.repositories.markets.internals.fx.fx_rate_key import FxRateKey


class FxRateValues(FxRateKey, SourceValues):
    """The columns of an `fx_rates` row.

    Attributes:
        usd_per_unit (float): The US dollars of one unit of the currency.
    """

    usd_per_unit: float

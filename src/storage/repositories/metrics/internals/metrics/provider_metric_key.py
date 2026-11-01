# First Party Imports.
from storage.internals.sources.source_values import SourceValues
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class ProviderMetricKey(ProviderParameters, SourceValues):
    """The key of a `provider_metrics` row: its provider, quarter, metric and source.

    Attributes:
        period (str): The quarter, written YYYYQn.
        metric (str): What is measured, as stored (an enumeration value).
    """

    period: str
    metric: str

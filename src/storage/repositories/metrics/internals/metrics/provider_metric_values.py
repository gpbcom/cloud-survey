# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.repositories.metrics.internals.metrics.provider_metric_key import ProviderMetricKey


class ProviderMetricValues(ProviderMetricKey):
    """The columns of a `provider_metrics` row.

    Attributes:
        value (float): The measure.
        source_url (Optional[str]): The address of the measure, `None` when unknown.
    """

    value: float
    source_url: Optional[str]

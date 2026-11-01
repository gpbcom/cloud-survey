# Standard Library Imports.
from typing import TypedDict

# First Party Imports.
from models.drivers.enums import MetricSource


class MetricSourceUpdate(TypedDict):
    """The source given to the measures read from the manual file.

    Attributes:
        source (MetricSource): The source of the measures.
    """

    source: MetricSource

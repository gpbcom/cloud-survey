# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class InstanceParameters(ProviderParameters):
    """The parameters reading the stored on-demand instance prices of a provider for the benchmark.

    Attributes:
        os (List[str]): The systems kept, every system when empty.
        required (str): The attribute values a price must have, as a JSON object.
        absent (List[str]): The attributes a price must not have (or have as `NA`).
        label_keys (List[str]): The attributes joined into the label of a price.
    """

    os: List[str]
    required: str
    absent: List[str]
    label_keys: List[str]

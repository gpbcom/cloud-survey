# Standard Library Imports.
from typing import TypedDict


class ProviderParameters(TypedDict):
    """The parameters of a query over a cloud provider.

    Attributes:
        provider (str): The provider, as stored (e.g. `amazon-web-services`).
    """

    provider: str

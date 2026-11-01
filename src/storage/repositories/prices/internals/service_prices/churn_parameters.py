# Standard Library Imports.
from datetime import datetime

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class ChurnParameters(ProviderParameters):
    """The parameters of the count of the prices of a provider closed since a date.

    Attributes:
        since (datetime): The earliest end counted.
    """

    since: datetime

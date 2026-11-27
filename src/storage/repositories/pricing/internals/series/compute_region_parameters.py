# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.internals.statements.sql_parameters import SqlParameters


class ComputeRegionParameters(SqlParameters):
    """The parameters of the regions of the compute prices.

    Attributes:
        systems (List[str]): The operating systems kept (lower case).
        excluded (List[str]): The service name patterns left out.
    """

    systems: List[str]
    excluded: List[str]

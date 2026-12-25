# Standard Library Imports.
from decimal import Decimal

# First Party Imports.
from storage.repositories.prices.internals.merges.merge_parameters import MergeParameters


class GuardParameters(MergeParameters):
    """The parameters of the check of the sources a crawl read whole but found almost empty.

    Attributes:
        rows (int): The current rows a source holds at least for the check to apply to it.
        share (Decimal): The share of those rows a crawl must find again for the others to be closed.
    """

    rows: int
    share: Decimal

# Standard Library Imports.
from typing import List, TypedDict

# First Party Imports.
from models.correspondence.enums import CardinalityClass


class ConceptQueryReset(TypedDict):
    """The filters of a concept query changed to count the concepts of every class.

    Attributes:
        cardinalities (List[CardinalityClass]): The class filter, emptied.
        limit (int): The largest number of concepts read.
    """

    cardinalities: List[CardinalityClass]
    limit: int

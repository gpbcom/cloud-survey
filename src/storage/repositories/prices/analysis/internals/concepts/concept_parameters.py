# Standard Library Imports.
from typing import TypedDict


class ConceptParameters(TypedDict):
    """The parameters of the products of a concept.

    Attributes:
        concept (int): The concept.
    """

    concept: int

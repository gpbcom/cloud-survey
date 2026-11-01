# First Party Imports.
from storage.internals.sources.source_values import SourceValues


class MemberValues(SourceValues):
    """The values of a `concept_members` row, its role left to its default.

    Attributes:
        concept_id (int): The concept.
        product_id (int): The catalogue product.
        confidence (int): How sure the language model is, from 0 to 100.
    """

    concept_id: int
    product_id: int
    confidence: int

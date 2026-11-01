# Standard Library Imports.
from typing import List, TypedDict

# First Party Imports.
from storage.repositories.taxonomy.internals.nodes.taxonomy_node_values import TaxonomyNodeValues


class TaxonomyPayload(TypedDict):
    """The raw values of the stored taxonomy.

    Attributes:
        nodes (List[TaxonomyNodeValues]): The domains and categories, in order.
    """

    nodes: List[TaxonomyNodeValues]

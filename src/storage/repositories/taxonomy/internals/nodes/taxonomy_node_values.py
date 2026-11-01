# First Party Imports.
from storage.repositories.taxonomy.internals.nodes.taxonomy_node_seed import TaxonomyNodeSeed


class TaxonomyNodeValues(TaxonomyNodeSeed):
    """The raw values of a stored taxonomy node, validated into a `TaxonomyNode`.

    Attributes:
        edited (bool): Whether a person edited the node.
    """

    edited: bool

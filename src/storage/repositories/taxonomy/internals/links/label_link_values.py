# First Party Imports.
from storage.internals.sources.source_values import SourceValues


class LabelLinkValues(SourceValues):
    """The values of a `label_links` row: a label telling a taxonomy node.

    Attributes:
        label_id (int): The source label.
        node_slug (str): The slug of the taxonomy category or domain.
    """

    label_id: int
    node_slug: str

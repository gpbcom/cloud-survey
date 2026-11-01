# First Party Imports.
from storage.internals.sources.source_values import SourceValues


class ExclusionUpdate(SourceValues):
    """The columns of a link made or removed by hand: who wrote it, and whether it is excluded.

    Attributes:
        excluded (bool): Whether the link is removed (the rules or the language model never add it back).
    """

    excluded: bool

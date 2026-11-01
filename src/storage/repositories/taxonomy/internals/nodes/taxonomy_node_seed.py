# Standard Library Imports.
from typing import List, Optional, TypedDict


class TaxonomyNodeSeed(TypedDict):
    """The values of a `taxonomy_nodes` row, as the taxonomy seed writes it.

    Attributes:
        slug (str): The identifier of the node.
        parent_slug (Optional[str]): The domain of a category, `None` for a domain.
        name_en (str): The English name.
        name_ru (str): The Russian name.
        name_zh (str): The Chinese name.
        description_en (str): What the node holds, in one English line.
        position (int): The order of the node among its siblings.
        audiences (List[str]): Who its items are meant for (`SoftwareCategory` values).
        umbrella (bool): Whether the category is the generic one of its domain.
        origin (str): Where the node comes from (a `NodeOrigin` value).
        hidden (bool): Whether the node is hidden from the pickers.
    """

    slug: str
    parent_slug: Optional[str]
    name_en: str
    name_ru: str
    name_zh: str
    description_en: str
    position: int
    audiences: List[str]
    umbrella: bool
    origin: str
    hidden: bool

# Standard Library Imports.
from datetime import datetime
from typing import List, Optional, TypedDict

# Third Party Imports.
from sqlalchemy import ColumnElement


class NodeSeedUpdate(TypedDict):
    """The columns of a stored node the taxonomy seed sets (the inserted values).

    Attributes:
        parent_slug (ColumnElement[Optional[str]]): The domain of a category.
        name_en (ColumnElement[str]): The English name.
        name_ru (ColumnElement[str]): The Russian name.
        name_zh (ColumnElement[str]): The Chinese name.
        description_en (ColumnElement[str]): What the node holds.
        position (ColumnElement[int]): The order of the node among its siblings.
        audiences (ColumnElement[List[str]]): Who its items are meant for.
        umbrella (ColumnElement[bool]): Whether the category is the generic one of its domain.
        hidden (ColumnElement[bool]): Whether the node is hidden.
        updated_at (ColumnElement[datetime]): When the node was last changed (`now()`).
    """

    parent_slug: ColumnElement[Optional[str]]
    name_en: ColumnElement[str]
    name_ru: ColumnElement[str]
    name_zh: ColumnElement[str]
    description_en: ColumnElement[str]
    position: ColumnElement[int]
    audiences: ColumnElement[List[str]]
    umbrella: ColumnElement[bool]
    hidden: ColumnElement[bool]
    updated_at: ColumnElement[datetime]

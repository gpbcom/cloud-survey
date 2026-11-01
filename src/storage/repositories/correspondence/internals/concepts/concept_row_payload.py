# Standard Library Imports.
from typing import List, Optional

from models.correspondence.rows.concept_member import ConceptMember
from storage.internals.names.name_key import NameKey

# First Party Imports.
from storage.internals.sources.source_values import SourceValues
from storage.repositories.internals.keys.id_key import IdKey


class ConceptRowPayload(IdKey, NameKey, SourceValues):
    """The raw values of a concept with its members, validated into a `ConceptRow`.

    Attributes:
        description (str): What it stands for.
        node_slug (Optional[str]): The taxonomy category it was found in.
        edited (bool): Whether a person changed it.
        members (List[ConceptMember]): Its services.
    """

    description: str
    node_slug: Optional[str]
    edited: bool
    members: List[ConceptMember]

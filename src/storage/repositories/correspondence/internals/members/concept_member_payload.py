# Standard Library Imports.
from typing import Optional

from storage.internals.names.name_key import NameKey

# First Party Imports.
from storage.internals.sources.source_values import SourceValues
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class ConceptMemberPayload(ProviderParameters, NameKey, SourceValues):
    """The raw values of a member of a concept, validated into a `ConceptMember`.

    Attributes:
        product_id (int): The storage identifier of the product.
        description (str): Its description, shortened.
        url (Optional[str]): Its page.
        role (str): How it matches the concept (a `MemberRole` value).
        confidence (int): How sure the language model is, from 0 to 100.
        deleted (bool): Whether it disappeared from its catalogue.
    """

    product_id: int
    description: str
    url: Optional[str]
    role: str
    confidence: int
    deleted: bool

# Standard Library Imports.
from typing import Optional, TypedDict


class CheckValues(TypedDict):
    """The values of a `correspondence_checks` row: a product matched in a category, or tried.

    Attributes:
        product_id (int): The catalogue product.
        node_slug (str): The taxonomy category it was matched in.
        fingerprint (Optional[bytes]): The content of the product the match was made for, `None` on a failure.
        llm_attempts (int): The failed attempts since the last match.
        llm_error (Optional[str]): Why the last attempt failed.
    """

    product_id: int
    node_slug: str
    fingerprint: Optional[bytes]
    llm_attempts: int
    llm_error: Optional[str]

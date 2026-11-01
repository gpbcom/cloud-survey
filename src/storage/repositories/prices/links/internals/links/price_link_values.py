# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class PriceLinkValues(ProviderParameters):
    """The values of a `price_links` row: the catalogue product of a priced service.

    Attributes:
        service (str): The service, as its prices name it.
        source_url (str): The source of its prices.
        detail (str): The product detail of its prices (`productName`), empty when they have none.
        product_id (int): The catalogue product.
    """

    service: str
    source_url: str
    detail: str
    product_id: int

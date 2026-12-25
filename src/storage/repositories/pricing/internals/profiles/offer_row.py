# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class OfferRow(ProviderParameters):
    """An offer an item of a use case may use, as read from the current prices.

    Attributes:
        region (str): Its region (`global` for a price of every region).
        sku_key (str): Its price key.
        service (str): Its service.
        offer (str): Its instance type, else its family, else its service.
        vcpu (Optional[float]): Its vCPUs.
        memory_gib (Optional[float]): Its memory, in GiB.
        storage_gib (Optional[float]): Its storage, in GiB.
        model (str): Its pricing model.
        term (str): Its commitment term.
        usd (float): Its price in US dollars per unit of the item, a commitment's upfront fee spread over its term.
        payment (str): How a commitment is paid (`No Upfront`, `Partial Upfront`, `All Upfront`), empty otherwise.
        upfront_usd (float): The upfront fee of a commitment for its whole term, in US dollars (0 without).
        arm (bool): Whether it is an ARM machine.
        byol (bool): Whether it prices the machine without the licence the company brings.
        storage (str): The access its storage class is made for (`frequent`, `infrequent`, `archive`).
        detail (str): Its description at the provider.
    """

    region: str
    sku_key: str
    service: str
    offer: str
    vcpu: Optional[float]
    memory_gib: Optional[float]
    storage_gib: Optional[float]
    model: str
    term: str
    usd: float
    payment: str
    upfront_usd: float
    arm: bool
    byol: bool
    storage: str
    detail: str

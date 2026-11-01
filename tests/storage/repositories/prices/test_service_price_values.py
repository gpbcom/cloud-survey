from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Optional

import pytest

from models.cloud.enums import CloudProvider, PriceSourceKind, PriceUnit
from models.cloud.prices.stored.stored_price import StoredPrice
from storage.exception import StorageReadError
from storage.storage import Storage

pytestmark = pytest.mark.db


def stored(sku: str, region: str, service: str = "Amazon EC2") -> StoredPrice:
    return StoredPrice(
        provider=CloudProvider.AWS,
        sku_key=sku,
        service=service,
        region=region,
        unit=PriceUnit.HOUR,
        unit_raw="Hrs",
        price=Decimal("0.1"),
        currency="USD",
        source_url="https://pricing.example/ec2.csv",
        source_kind=PriceSourceKind.API,
        fingerprint="f",
    )


async def test_the_values_of_a_column_are_listed_once_in_order(storage: Storage) -> None:
    for sku, region in (("a", "us-east-1"), ("b", "eu-west-1"), ("c", "us-east-1")):
        await storage.prices.create(stored(sku, region))
    await storage.prices.create(stored("d", "ap-south-1", service="Amazon S3"))
    closed = await storage.prices.create(stored("e", "sa-east-1"))
    assert closed.id is not None
    await storage.prices.close(closed.id)

    regions = await storage.prices.values("region", {"service": ["Amazon EC2"]})
    services = await storage.prices.values("service")

    assert regions == ["eu-west-1", "us-east-1"]
    assert services == ["Amazon EC2", "Amazon S3"]
    assert await storage.prices.values("region", {"service": ["Amazon EC2"]}, limit=1) == ["eu-west-1"]


@pytest.mark.parametrize(("column", "filters"), [("nope", None), ("region", {"nope": ["x"]})])
async def test_an_unknown_column_is_refused(
    storage: Storage, column: str, filters: Optional[Dict[str, List[str]]]
) -> None:
    with pytest.raises(StorageReadError):
        await storage.prices.values(column, filters)

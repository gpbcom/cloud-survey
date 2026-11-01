from __future__ import annotations

from datetime import UTC, datetime
from typing import Dict

import pytest

from models.cloud.enums import CloudProvider
from models.cloud.prices.stored.price_link import PriceLink
from models.cloud.products.product import CloudProduct
from storage.exception import StorageWriteError
from storage.storage import Storage

pytestmark = pytest.mark.db

PROVIDER = CloudProvider.AWS.value
SOURCE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/us-east-1/index.csv"


async def products(storage: Storage) -> Dict[str, int]:
    async with storage.catalogues.writer(CloudProvider.AWS, datetime(2026, 10, 1, tzinfo=UTC), 60.0) as writer:
        for name in ("Amazon EC2", "Amazon EBS"):
            await writer.add(CloudProduct(name=name, description=name, url=f"https://aws.example/{name}"))
        await writer.finish()
    return {name: product for product, (name, _) in (await storage.catalogues.live_pages(CloudProvider.AWS)).items()}


class TestPriceLinkRepository:
    async def test_a_link_is_created_read_updated_listed_and_deleted(self, storage: Storage) -> None:
        ids = await products(storage)
        link = PriceLink(
            provider=CloudProvider.AWS, service="AmazonEC2", source_url=SOURCE, product_id=ids["Amazon EC2"]
        )

        created = await storage.price_links.create(link)
        assert created.id is not None
        assert await storage.price_links.read(created.id) == created
        assert await storage.price_links.update(created.model_copy(update={"product_id": ids["Amazon EBS"]}))
        assert [one.product_id for one in await storage.price_links.list([PROVIDER])] == [ids["Amazon EBS"]]
        assert await storage.price_links.list(product_ids=[ids["Amazon EC2"]]) == []
        assert await storage.price_links.delete(created.id)
        assert await storage.price_links.read(created.id) is None
        assert not await storage.price_links.delete(created.id)

    async def test_a_service_source_and_detail_is_linked_once(self, storage: Storage) -> None:
        ids = await products(storage)
        link = PriceLink(
            provider=CloudProvider.AWS, service="AmazonEC2", source_url=SOURCE, product_id=ids["Amazon EC2"]
        )
        await storage.price_links.create(link)

        with pytest.raises(StorageWriteError):
            await storage.price_links.create(link)

    async def test_adding_relinks_a_service_and_keeps_the_first_of_duplicates(self, storage: Storage) -> None:
        ids = await products(storage)
        await storage.price_links.add(PROVIDER, [("AmazonEC2", SOURCE, "", ids["Amazon EC2"])])

        written = await storage.price_links.add(
            PROVIDER,
            [
                ("AmazonEC2", SOURCE, "", ids["Amazon EBS"]),
                ("AmazonEC2", SOURCE, "", ids["Amazon EC2"]),
                ("AmazonEC2", SOURCE, "Linux", ids["Amazon EC2"]),
            ],
        )

        listed = {(one.detail, one.product_id) for one in await storage.price_links.list([PROVIDER])}
        assert written == 2
        assert listed == {("", ids["Amazon EBS"]), ("Linux", ids["Amazon EC2"])}

    async def test_replacing_rewrites_the_links_of_one_provider_only(self, storage: Storage) -> None:
        ids = await products(storage)
        await storage.price_links.add(PROVIDER, [("AmazonEC2", SOURCE, "", ids["Amazon EC2"])])
        await storage.price_links.add(
            "scaleway", [("Instances", "https://scaleway.example/list", "", ids["Amazon EC2"])]
        )

        written = await storage.price_links.replace(PROVIDER, [("AmazonEBS", SOURCE, "", ids["Amazon EBS"])])

        assert written == 1
        assert [one.service for one in await storage.price_links.list([PROVIDER])] == ["AmazonEBS"]
        assert [one.service for one in await storage.price_links.list(["scaleway"])] == ["Instances"]
        assert await storage.price_links.replace(PROVIDER, []) == 0
        assert await storage.price_links.list([PROVIDER]) == []

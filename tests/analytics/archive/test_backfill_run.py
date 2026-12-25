from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import AsyncIterator, Dict, List, NamedTuple, Tuple
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from scrapling.spiders import Response

from analytics.archive.backfill_run import ArchiveBackfillRun
from crawler.archive.archived_sources.crawler import ArchivedSourceCrawler
from crawler.archive.wayback_prices.crawler import WaybackPriceCrawler
from crawler.cloud.base import PriceItem
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveName
from models.archive.survey.archive_survey import ArchiveSurvey
from models.archive.survey.archive_survey_row import ArchiveSurveyRow
from models.archive.survey.offer_version import OfferVersion
from models.cloud.enums import CloudProvider, PriceFactKind, PriceSourceKind, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice

FILE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{offer}/{version}/{region}/index.csv"


class Usage(NamedTuple):
    total: int
    used: int
    free: int


@pytest.fixture
def run() -> ArchiveBackfillRun:
    return ArchiveBackfillRun(MagicMock())


def test_a_step_of_zero_reads_every_version_before_the_live_crawls(run: ArchiveBackfillRun) -> None:
    history = [OfferVersion(version=f"2016{month:02d}01000000", begins=date(2016, month, 1)) for month in (1, 2, 12)]

    picked = run._steps(history, 0, datetime(2016, 12, 1, tzinfo=UTC))

    assert [version.begins.month for version in picked] == [1, 2]


def test_without_configured_offers_every_offer_is_read_the_key_ones_first(run: ArchiveBackfillRun) -> None:
    config = ArchiveConfig(aws_key_offers=["AmazonS3", "AmazonEC2", "AmazonGone"])

    offers = run._offers(config, ["AWSLambda", "AmazonEC2", "AmazonS3", "AmazonRDS"])

    assert offers == ["AmazonS3", "AmazonEC2", "AWSLambda", "AmazonRDS"]
    assert run._offers(ArchiveConfig(aws_backfill_offers=["AmazonRDS"]), ["AmazonEC2"]) == ["AmazonRDS"]
    key_only = ArchiveConfig(aws_key_offers=["AmazonS3", "AmazonEC2"], aws_backfill_key_offers_only=True)
    assert run._offers(key_only, ["AWSLambda", "AmazonEC2", "AmazonS3"]) == ["AmazonS3", "AmazonEC2"]


def test_aws_captures_are_read_after_every_other_provider(run: ArchiveBackfillRun) -> None:
    providers = [CloudProvider.AZURE, CloudProvider.AWS, CloudProvider.GCP]

    assert run._ordered(providers) == [CloudProvider.AZURE, CloudProvider.GCP, CloudProvider.AWS]
    assert run._ordered([CloudProvider.GCP]) == [CloudProvider.GCP]


async def test_the_internet_archive_reads_aws_pages_last(run: ArchiveBackfillRun) -> None:
    read: List[CloudProvider] = []

    async def target(
        provider: CloudProvider, target: ArchiveTarget, config: ArchiveConfig, done: Dict[str, int]
    ) -> Tuple[int, int]:
        read.append(provider)
        return 0, 0

    with (
        patch.object(run.files, "config", return_value=ArchiveConfig()),
        patch.object(run, "_pages", return_value=[MagicMock()]),
        patch.object(run, "_done", AsyncMock(return_value={})),
        patch.object(run, "_disk_full", return_value=False),
        patch.object(run, "_wayback_target", side_effect=target),
    ):
        await run.wayback([CloudProvider.AWS, CloudProvider.AZURE, CloudProvider.OVH])

    assert read == [CloudProvider.AZURE, CloudProvider.OVH, CloudProvider.AWS]


def test_a_version_is_bounded_by_the_next_one_merged_of_its_region(run: ArchiveBackfillRun) -> None:
    done: Dict[str, int] = {
        FILE.format(offer="AmazonEC2", version="20160101", region="us-east-1"): 10,
        FILE.format(offer="AmazonEC2", version="20160401", region="us-east-1"): 12,
        FILE.format(offer="AmazonEC2", version="20160701", region="us-east-1"): 0,
        FILE.format(offer="AmazonEC2", version="20160401", region="eu-west-1"): 8,
    }
    begins = {f"2016{month:02d}01": date(2016, month, 1) for month in (1, 2, 4, 7)}

    merged = run._merged_versions(done)

    assert merged == {("AmazonEC2", "us-east-1"): ["20160101", "20160401"], ("AmazonEC2", "eu-west-1"): ["20160401"]}
    versions: List[str] = merged[("AmazonEC2", "us-east-1")]
    assert run._bound(begins, versions, date(2016, 2, 1)) == datetime(2016, 4, 1, tzinfo=UTC)
    assert run._bound(begins, versions, date(2016, 4, 1)) is None


def test_the_backfill_stops_when_the_disk_is_almost_full(run: ArchiveBackfillRun) -> None:
    config = ArchiveConfig(disk_path="/", min_free_disk_gb=60)
    gigabyte = ArchiveBackfillRun.GIGABYTE

    with patch("analytics.archive.backfill_run.shutil.disk_usage", return_value=Usage(0, 0, 59 * gigabyte)):
        assert run._disk_full(config)
    with patch("analytics.archive.backfill_run.shutil.disk_usage", return_value=Usage(0, 0, 61 * gigabyte)):
        assert not run._disk_full(config)


def source_price(key: str, url: str, day: date) -> ServicePrice:
    return ServicePrice(
        provider=CloudProvider.OVH,
        sku_key=key,
        service="Public Cloud",
        unit=PriceUnit.HOUR,
        unit_raw="hour",
        price=Decimal("0.1"),
        currency="EUR",
        source_url=url,
        source_kind=PriceSourceKind.ARCHIVED_SOURCE,
        captured=day,
    )


def storage() -> MagicMock:
    store = MagicMock()
    store.prices.stage = AsyncMock(return_value=1)
    store.prices.backfill = AsyncMock(return_value=(0, 1))
    store.prices.live_start = AsyncMock(return_value=datetime(2026, 10, 1, tzinfo=UTC))
    store.prices.end_backfill = AsyncMock(return_value=0)
    store.price_sources.upsert = AsyncMock()
    return store


async def test_each_source_capture_is_one_snapshot_merged_whole_only_when_complete() -> None:
    target = ArchiveTarget(url="eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=FR", kind="source")
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], ArchiveConfig(), None)
    first, second = (
        f"https://web.archive.org/web/{stamp}id_/https://{target.url}" for stamp in ("20200101", "20210101")
    )
    crawler.snapshots = {first: (target.url, "2020-01-01"), second: (target.url, "2021-01-01")}
    crawler.whole = {(target.url, "2021-01-01")}
    crawler.bounds = {(target.url, "2020-01-01"): date(2021, 1, 1)}
    items = [
        crawler._price_item(source_price(key, url, day))
        for key, url, day in (
            ("a", first, date(2020, 1, 1)),
            ("b", first, date(2020, 1, 1)),
            ("a", second, date(2021, 1, 1)),
        )
    ]

    async def stream() -> AsyncIterator[PriceItem]:
        for item in items:
            yield item

    store = storage()
    done: Dict[str, int] = {}
    with patch.object(crawler, "stream", stream):
        result = await ArchiveBackfillRun(store)._replay_target(CloudProvider.OVH, target, crawler, done)

    calls = store.prices.backfill.await_args_list
    assert result == (0, 2)
    assert [(call.args[2], call.kwargs["whole"], call.kwargs["until"]) for call in calls] == [
        (datetime(2020, 1, 1, tzinfo=UTC), False, datetime(2021, 1, 1, tzinfo=UTC)),
        (datetime(2021, 1, 1, tzinfo=UTC), True, None),
    ]
    assert PriceSourceKind.ARCHIVED_SOURCE.value in calls[0].args[3]
    assert PriceSourceKind.COMMONCRAWL.value in calls[0].args[3]
    assert [len(call.args[1]) for call in store.prices.stage.await_args_list] == [2, 1]


def test_aws_sources_are_never_replayed(run: ArchiveBackfillRun) -> None:
    assert run._live(CloudProvider.AWS, ArchiveConfig()) is None
    live = run._live(CloudProvider.OVH, ArchiveConfig(request_delay_ms=2000))
    assert live is not None
    assert live.prices_mode
    assert live.download_delay == 2.0


def test_the_sources_read_are_those_captured_in_each_archive() -> None:
    config = ArchiveConfig.model_validate(
        {
            "common_crawl": {"providers": ["civo"]},
            "providers": {
                "civo": [
                    {"url": "www.civo.com/pricing"},
                    {"url": "www.civo.com/pricing", "kind": "source"},
                    {"url": "api.civo.com/prices", "kind": "source"},
                ]
            },
        }
    )
    rows = [
        ArchiveSurveyRow(
            provider="civo", url="www.civo.com/pricing", match="exact", kind=kind, captures=3, archive=name
        )
        for kind, name in (("page", "wayback"), ("source", "wayback"), ("page", "common-crawl"))
    ]
    files = MagicMock()
    files.survey.return_value = ArchiveSurvey(rows=rows)
    run = ArchiveBackfillRun(MagicMock(), files)

    wayback = run._archived(CloudProvider.CIVO, config, ArchiveName.WAYBACK)
    common = run._archived(CloudProvider.CIVO, config, ArchiveName.COMMON_CRAWL)

    assert [(target.url, target.kind.value) for target in wayback] == [("www.civo.com/pricing", "source")]
    assert [(target.url, target.kind.value) for target in common] == [("www.civo.com/pricing", "page")]


async def test_many_small_snapshots_are_staged_before_the_target_ends() -> None:
    target = ArchiveTarget(url="prices.azure.com/api/retail/prices", kind="source")
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], ArchiveConfig(), None)
    first, second = (
        f"https://web.archive.org/web/{stamp}id_/https://{target.url}" for stamp in ("20200101", "20210101")
    )
    crawler.snapshots = {first: (target.url, "2020-01-01"), second: (target.url, "2021-01-01")}
    items = [
        crawler._price_item(source_price(key, url, day))
        for key, url, day in (
            ("a", first, date(2020, 1, 1)),
            ("a", second, date(2021, 1, 1)),
            ("b", first, date(2020, 1, 1)),
        )
    ]

    async def stream() -> AsyncIterator[PriceItem]:
        for item in items:
            yield item

    store = storage()
    with patch.object(crawler, "stream", stream), patch.object(ArchiveBackfillRun, "PENDING_LIMIT", 2):
        await ArchiveBackfillRun(store)._replay_target(CloudProvider.OVH, target, crawler, {})

    staged = [(call.args[0], len(call.args[1])) for call in store.prices.stage.await_args_list]
    assert [count for _, count in staged] == [1, 1, 1]
    assert staged[0][0] == staged[2][0]
    assert len(store.prices.backfill.await_args_list) == 2


def settled(crawler: ArchivedSourceCrawler, service: str, day: str) -> PriceItem:
    return {
        crawler.PRICE_KIND_KEY: PriceFactKind.SETTLED.value,
        crawler.SETTLED_SERVICE_KEY: service,
        crawler.SETTLED_DAY_KEY: day,
    }


async def test_a_settled_snapshot_is_merged_and_recorded_before_the_target_ends(
    caplog: pytest.LogCaptureFixture,
) -> None:
    target = ArchiveTarget(url="eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=FR", kind="source")
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], ArchiveConfig(), None)
    first, second = (
        f"https://web.archive.org/web/{stamp}id_/https://{target.url}" for stamp in ("20200101", "20210101")
    )
    crawler.snapshots = {first: (target.url, "2020-01-01"), second: (target.url, "2021-01-01")}
    crawler.whole = {(target.url, "2020-01-01"), (target.url, "2021-01-01")}
    for url, stamp in ((first, "20200101"), (second, "20210101")):
        crawler._record_price_source(url, 1, version=stamp)
    crawler.snapshot_sources = {(target.url, "2020-01-01"): [first], (target.url, "2021-01-01"): [second]}
    store = storage()

    async def stream() -> AsyncIterator[PriceItem]:
        yield crawler._price_item(source_price("a", second, date(2021, 1, 1)))
        yield settled(crawler, target.url, "2021-01-01")
        assert store.prices.backfill.await_count == 1
        assert [source.source_key for source in store.price_sources.upsert.await_args.args[0]] == [second]
        yield crawler._price_item(source_price("a", first, date(2020, 1, 1)))
        yield settled(crawler, target.url, "2020-01-01")

    done: Dict[str, int] = {}
    with patch.object(crawler, "stream", stream), caplog.at_level(logging.INFO, "analytics.archive.backfill_run"):
        result = await ArchiveBackfillRun(store)._replay_target(CloudProvider.OVH, target, crawler, done)

    calls = store.prices.backfill.await_args_list
    assert result == (0, 2)
    assert [(call.args[2], call.kwargs["whole"], call.kwargs["until"]) for call in calls] == [
        (datetime(2021, 1, 1, tzinfo=UTC), True, None),
        (datetime(2020, 1, 1, tzinfo=UTC), True, datetime(2021, 1, 1, tzinfo=UTC)),
    ]
    assert done == {first: 1, second: 1}
    assert (
        "history of eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=FR: 2 snapshots merged" in caplog.text
    )


async def test_the_page_history_counts_the_snapshots_merged_as_they_settle_and_as_the_target_ends(
    caplog: pytest.LogCaptureFixture,
) -> None:
    target = ArchiveTarget(url="www.civo.com/pricing")
    first, second = (
        f"https://web.archive.org/web/{stamp}id_/https://{target.url}" for stamp in ("20200101", "20210101")
    )

    async def stream(crawler: WaybackPriceCrawler) -> AsyncIterator[PriceItem]:
        yield crawler._price_item(source_price("a", first, date(2020, 1, 1)).model_copy(update={"service": target.url}))
        yield {
            crawler.PRICE_KIND_KEY: PriceFactKind.SETTLED.value,
            crawler.SETTLED_SERVICE_KEY: target.url,
            crawler.SETTLED_DAY_KEY: "2020-01-01",
        }
        yield crawler._price_item(
            source_price("a", second, date(2021, 1, 1)).model_copy(update={"service": target.url})
        )

    store = storage()
    with (
        patch.object(WaybackPriceCrawler, "stream", stream),
        caplog.at_level(logging.INFO, "analytics.archive.backfill_run"),
    ):
        result = await ArchiveBackfillRun(store)._wayback_target(CloudProvider.CIVO, target, ArchiveConfig(), {})

    assert result == (0, 2)
    assert "history of www.civo.com/pricing: 2 snapshots merged" in caplog.text


async def test_a_prefix_read_until_a_day_ends_the_rows_of_every_page_it_lists() -> None:
    target = ArchiveTarget(url="buy.cloud.tencent.com/price/", match="prefix", until=date(2019, 12, 31))
    listing = json.dumps(
        [
            ["urlkey", "timestamp", "original"],
            ["com,tencent,cloud,buy)/price/cvm", "20190820000000", "https://buy.cloud.tencent.com/price/cvm"],
            [
                "com,tencent,cloud,buy)/price/cos?spm=1",
                "20190820000000",
                "https://buy.cloud.tencent.com/price/cos?spm=1",
            ],
        ]
    )

    async def stream(crawler: WaybackPriceCrawler) -> AsyncIterator[PriceItem]:
        (request,) = [request async for request in crawler.start_requests()]
        answer = Response(
            url=request.url,
            content=listing.encode(),
            status=200,
            reason="OK",
            cookies={},
            headers={},
            request_headers={},
            meta=dict(request.meta),
        )
        crawler._listed_pages(answer)
        listed: List[PriceItem] = []
        for item in listed:
            yield item

    store = storage()
    with patch.object(WaybackPriceCrawler, "stream", stream):
        await ArchiveBackfillRun(store)._wayback_target(CloudProvider.TENCENT, target, ArchiveConfig(), {})

    assert sorted(call.args[2] for call in store.prices.end_backfill.await_args_list) == [
        "buy.cloud.tencent.com/price/",
        "buy.cloud.tencent.com/price/cos",
        "buy.cloud.tencent.com/price/cos?spm=1",
        "buy.cloud.tencent.com/price/cvm",
    ]
    assert {call.args[3] for call in store.prices.end_backfill.await_args_list} == {datetime(2019, 12, 31, tzinfo=UTC)}


async def test_prices_after_their_snapshot_was_merged_end_no_other_price() -> None:
    target = ArchiveTarget(url="eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=FR", kind="source")
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], ArchiveConfig(), None)
    url = f"https://web.archive.org/web/20200101id_/https://{target.url}"
    crawler.snapshots = {url: (target.url, "2020-01-01")}
    crawler.whole = {(target.url, "2020-01-01")}

    async def stream() -> AsyncIterator[PriceItem]:
        yield crawler._price_item(source_price("a", url, date(2020, 1, 1)))
        yield settled(crawler, target.url, "2020-01-01")
        yield crawler._price_item(source_price("b", url, date(2020, 1, 1)))

    store = storage()
    with patch.object(crawler, "stream", stream):
        await ArchiveBackfillRun(store)._replay_target(CloudProvider.OVH, target, crawler, {})

    calls = store.prices.backfill.await_args_list
    assert [call.kwargs["whole"] for call in calls] == [True, False]
    assert calls[0].args[0] != calls[1].args[0]

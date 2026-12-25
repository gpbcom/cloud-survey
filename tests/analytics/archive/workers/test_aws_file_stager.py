from __future__ import annotations

import asyncio
import pickle
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import AsyncGenerator, ClassVar, Dict, List, Optional, Set, Tuple
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import JsonValue

from analytics.archive.backfill_run import ArchiveBackfillRun
from analytics.archive.exception import ArchiveError
from analytics.archive.workers.aws_file_stager import AwsFileStager
from models.archive.config.archive_config import ArchiveConfig
from models.archive.survey.offer_version import OfferVersion
from models.archive.survey.offer_versions import OfferVersions
from models.archive.workers.aws_file_job import AwsFileJob
from models.archive.workers.aws_file_share import AwsFileShare
from models.cloud.enums import CloudProvider, PriceSourceKind, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.prices.stored.price_source import PriceSource
from models.configuration.storage.settings import StorageSettings
from storage.exception import StorageWriteError

VERSION = OfferVersion(version="20190405005217", begins=date(2019, 4, 1))
FILE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20190405005217/{region}/index.csv"
INDEX = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20190405005217/region_index.json"


def price(region: str, sku: str) -> ServicePrice:
    return ServicePrice(
        provider=CloudProvider.AWS,
        service="AmazonEC2",
        sku_key=sku,
        region=region,
        unit=PriceUnit.HOUR,
        unit_raw="Hrs",
        price=Decimal("0.1"),
        currency="USD",
        source_url=FILE.format(region=region),
        source_kind=PriceSourceKind.LIST_VERSION,
    )


class FakeCrawler:
    """The AWS archive crawler, streaming three prices of two region files."""

    PRICE_MODEL_KEY: ClassVar[str] = "model"
    broken: ClassVar[bool] = False

    def __init__(self, offer: str, version: OfferVersion, regions: List[str], done: Dict[str, int], **shared: int):
        self.shared = shared
        self.price_reads = {FILE.format(region=region): MagicMock(spec=PriceSource) for region in ("a-1", "b-2")}
        self.price_failures: Set[str] = set()

    def use_prices(self, provider: CloudProvider, sources: Dict[str, str], delay_s: float) -> None:
        self.delay_s = delay_s

    async def stream(self) -> AsyncGenerator[Dict[str, JsonValue]]:
        for region, sku in (("a-1", "x"), ("b-2", "y"), ("a-1", "z")):
            if self.broken and sku == "z":
                raise StorageWriteError("staging", "disk full")
            yield {self.PRICE_MODEL_KEY: price(region, sku)}  # type: ignore[dict-item]


def job(share: int = 0, shares: int = 1, batch: int = 2) -> AwsFileJob:
    return AwsFileJob(
        offer="AmazonEC2",
        version=VERSION,
        share=share,
        shares=shares,
        delay_s=0.2,
        batch=batch,
        storage=StorageSettings(),
    )


@pytest.fixture(autouse=True)
def crawler(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("analytics.archive.workers.aws_file_stager.AwsArchivePriceCrawler", FakeCrawler)
    monkeypatch.setattr(FakeCrawler, "broken", False)


async def test_each_file_is_staged_under_its_own_run_in_batches() -> None:
    storage = MagicMock()
    storage.prices.stage = AsyncMock(side_effect=lambda run, batch: len(batch))

    share = await AwsFileStager(job()).run(storage)

    assert share.staged == 3
    assert set(share.runs) == {FILE.format(region="a-1"), FILE.format(region="b-2")}
    assert len(set(share.runs.values())) == 2, "one run per file"
    assert [len(call.args[1]) for call in storage.prices.stage.await_args_list] == [2, 1], "a-1 in a batch of two"
    assert len(share.reads) == 2
    assert share.error is None


async def test_a_storage_failure_is_returned_not_raised() -> None:
    FakeCrawler.broken = True
    storage = MagicMock()
    storage.prices.stage = AsyncMock(side_effect=lambda run, batch: len(batch))

    share = await AwsFileStager(job()).run(storage)

    assert share.error is not None
    assert "disk full" in share.error
    assert share.reads == [], "nothing is recorded as read"


def test_a_job_and_its_share_cross_the_process_boundary() -> None:
    share = AwsFileShare(runs={"file": "run"}, staged=3, failures=["broken"], error=None)

    assert pickle.loads(pickle.dumps(job(1, 8))) == job(1, 8)
    assert pickle.loads(pickle.dumps(share)) == share


def backfill(shares: List[AwsFileShare]) -> ArchiveBackfillRun:
    storage = MagicMock()
    storage.settings = StorageSettings()
    storage.prices.backfill = AsyncMock(return_value=(1, 2))
    storage.prices.discard = AsyncMock(return_value=0)
    storage.price_sources.upsert = AsyncMock()
    stager = MagicMock()
    stager.return_value.run = AsyncMock(side_effect=shares)
    run = ArchiveBackfillRun(storage)
    run.stager = stager  # type: ignore[attr-defined]
    return run


def read(region: str) -> PriceSource:
    return PriceSource(
        provider=CloudProvider.AWS, source_key=FILE.format(region=region), version=VERSION.version, rows=1
    )


async def version_of(run: ArchiveBackfillRun, workers: int) -> Optional[tuple[int, int]]:
    config = ArchiveConfig(aws_workers=workers)
    live = datetime(2026, 11, 24, tzinfo=UTC)
    with patch("analytics.archive.backfill_run.AwsFileStager", run.stager):  # type: ignore[attr-defined]
        shares = await run._stage_version("AmazonEC2", VERSION, [], {}, config, None)
        return await run._merge_version("AmazonEC2", VERSION, [], shares, live, {}, {}, {}, config, INDEX)


async def test_the_shares_are_merged_one_by_one_and_the_version_recorded_whole_once() -> None:
    run = backfill(
        [
            AwsFileShare(runs={FILE.format(region="a-1"): "r1"}, staged=5, reads=[read("a-1")]),
            AwsFileShare(runs={FILE.format(region="b-2"): "r2"}, staged=7, reads=[read("b-2")]),
        ]
    )

    assert await version_of(run, 2) == (2, 4)

    assert [call.args[0] for call in run.storage.prices.backfill.await_args_list] == ["r1", "r2"]  # type: ignore[attr-defined]
    (recorded,) = run.storage.price_sources.upsert.await_args.args  # type: ignore[attr-defined]
    assert [source.source_key for source in recorded] == [FILE.format(region="a-1"), FILE.format(region="b-2"), INDEX]
    assert recorded[-1].rows == 12, "the whole version: every share's prices"


async def test_a_share_that_stopped_discards_the_version() -> None:
    run = backfill(
        [
            AwsFileShare(runs={FILE.format(region="a-1"): "r1"}, staged=5, reads=[read("a-1")]),
            AwsFileShare(runs={FILE.format(region="b-2"): "r2"}, error="disk full"),
        ]
    )

    with pytest.raises(ArchiveError, match="disk full"):
        await version_of(run, 2)

    assert sorted(call.args[0] for call in run.storage.prices.discard.await_args_list) == ["r1", "r2"]  # type: ignore[attr-defined]
    run.storage.prices.backfill.assert_not_awaited()  # type: ignore[attr-defined]
    run.storage.price_sources.upsert.assert_not_awaited()  # type: ignore[attr-defined]


def history(count: int) -> OfferVersions:
    return OfferVersions(
        offer="AmazonEC2",
        versions=count,
        first=date(2019, 1, 1),
        last=date(2019, count, 1),
        history=[
            OfferVersion(version=f"2019{month:02d}01000000", begins=date(2019, month, 1))
            for month in range(1, count + 1)
        ],
    )


async def test_the_next_version_is_staged_while_the_current_one_merges() -> None:
    steps: List[str] = []
    run = ArchiveBackfillRun(MagicMock())

    async def stage(
        offer: str,
        version: OfferVersion,
        regions: List[str],
        done: Dict[str, int],
        config: ArchiveConfig,
        pool: Optional[ProcessPoolExecutor],
    ) -> List[AwsFileShare]:
        steps.append(f"stage {version.begins.month}")
        await asyncio.sleep(0)
        return [AwsFileShare(runs={f"file-{version.begins.month}": f"run-{version.begins.month}"})]

    async def merge(
        offer: str,
        version: OfferVersion,
        regions: List[str],
        shares: List[AwsFileShare],
        live: datetime,
        done: Dict[str, int],
        merged: Dict[Tuple[str, str], List[str]],
        begins: Dict[str, date],
        config: ArchiveConfig,
        index: str,
    ) -> Tuple[int, int]:
        steps.append(f"merge {version.begins.month}")
        return 0, 1

    with (
        patch.object(run, "_stage_version", side_effect=stage),
        patch.object(run, "_merge_version", side_effect=merge),
        patch.object(run, "_disk_full", return_value=False),
    ):
        result = await run._offers_read(
            ArchiveConfig(aws_backfill_offers=["AmazonEC2"]),
            {"AmazonEC2": history(3)},
            datetime(2026, 1, 1, tzinfo=UTC),
            {},
            {},
            None,
        )

    assert result == (0, 3)
    assert steps.index("stage 2") < steps.index("merge 1"), "version 2 is staged before version 1 merges"
    assert [step for step in steps if step.startswith("merge")] == ["merge 1", "merge 2", "merge 3"], "in order"


async def test_a_version_staged_but_never_merged_is_discarded() -> None:
    run = ArchiveBackfillRun(MagicMock())
    run.storage.prices.discard = AsyncMock(return_value=0)

    async def stage(
        offer: str,
        version: OfferVersion,
        regions: List[str],
        done: Dict[str, int],
        config: ArchiveConfig,
        pool: Optional[ProcessPoolExecutor],
    ) -> List[AwsFileShare]:
        return [AwsFileShare(runs={f"file-{version.begins.month}": f"run-{version.begins.month}"})]

    with (
        patch.object(run, "_stage_version", side_effect=stage),
        patch.object(run, "_merge_version", side_effect=StorageWriteError("history", "lock timeout")),
        patch.object(run, "_disk_full", return_value=False),
        pytest.raises(StorageWriteError),
    ):
        await run._offers_read(
            ArchiveConfig(aws_backfill_offers=["AmazonEC2"]),
            {"AmazonEC2": history(3)},
            datetime(2026, 1, 1, tzinfo=UTC),
            {},
            {},
            None,
        )

    assert [call.args[0] for call in run.storage.prices.discard.await_args_list] == ["run-2"], (
        "the version staged ahead"
    )

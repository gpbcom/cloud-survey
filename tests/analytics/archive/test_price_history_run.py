from __future__ import annotations

import asyncio
from logging import Logger
from typing import AbstractSet, ClassVar, List, Optional, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.archive.exception import ArchiveError
from analytics.archive.price_history_run import PriceHistoryRun
from models.archive.enums import BackfillArchive
from models.archive.survey.archive_survey import ArchiveSurvey
from models.cloud.enums import CloudProvider

AWS, AZURE = CloudProvider.AWS, CloudProvider.AZURE


class Steps:
    """What the fakes were asked, in order."""

    done: ClassVar[List[str]] = []
    survey_error: ClassVar[Optional[ArchiveError]] = None
    wayback_error: ClassVar[Optional[ArchiveError]] = None
    configured: ClassVar[bool] = True
    common_crawl_started: ClassVar[Optional[asyncio.Event]] = None


class FakeSurvey:
    def __init__(self, logger: Optional[Logger] = None) -> None:
        self.logger = logger

    async def run(self, providers: Optional[List[CloudProvider]] = None, missing: bool = False) -> ArchiveSurvey:
        Steps.done.append(f"survey {providers} missing={missing}")
        if Steps.survey_error is not None:
            raise Steps.survey_error
        return MagicMock(rows=[])


class FakeBackfill:
    def __init__(self, storage: MagicMock, logger: Optional[Logger] = None) -> None:
        self.storage = storage

    async def aws(self) -> Tuple[int, int]:
        if Steps.common_crawl_started is not None:
            await asyncio.wait_for(Steps.common_crawl_started.wait(), timeout=2)
        Steps.done.append("aws")
        return 1, 10

    async def wayback(self, providers: Optional[List[CloudProvider]] = None) -> Tuple[int, int]:
        Steps.done.append(f"wayback {providers}")
        if Steps.wayback_error is not None:
            raise Steps.wayback_error
        return 0, 2

    async def sources(self, providers: Optional[List[CloudProvider]] = None) -> Tuple[int, int]:
        Steps.done.append(f"sources {providers}")
        return 0, 3

    async def common_crawl(self, providers: Optional[List[CloudProvider]] = None) -> Tuple[int, int]:
        if Steps.common_crawl_started is not None:
            Steps.common_crawl_started.set()
        Steps.done.append(f"common-crawl {providers}")
        return 0, 4


class FakeComparison:
    def __init__(self, storage: MagicMock, logger: Optional[Logger] = None) -> None:
        self.storage = storage

    async def fill(self, changed: int = 0) -> int:
        Steps.done.append(f"compare {changed}")
        return 7


class FakeMatcher:
    def __init__(self, storage: MagicMock, settings: MagicMock) -> None:
        self.storage = storage

    def is_configured(self) -> bool:
        return Steps.configured


@pytest.fixture(autouse=True)
def fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    Steps.done, Steps.survey_error, Steps.wayback_error, Steps.configured = [], None, None, True
    Steps.common_crawl_started = None
    for name, fake in (
        ("ArchiveSurveyRun", FakeSurvey),
        ("ArchiveBackfillRun", FakeBackfill),
        ("ComparisonFill", FakeComparison),
        ("ServiceMatcher", FakeMatcher),
    ):
        monkeypatch.setattr(f"analytics.archive.price_history_run.{name}", fake)


def runner() -> MagicMock:
    built = MagicMock()
    built.correspond = AsyncMock(side_effect=lambda: Steps.done.append("correspond") or 42)
    return built


async def test_the_fill_surveys_then_backfills_and_matches() -> None:
    fill = await PriceHistoryRun(runner()).run()

    assert Steps.done[0] == "survey None missing=True", "the backfill reads the survey"
    assert sorted(Steps.done[1:]) == sorted(
        ["aws", "wayback None", "sources None", "common-crawl None", "compare 20", "correspond"]
    )
    assert Steps.done.index("wayback None") < Steps.done.index("sources None"), "one Internet Archive lane"
    assert Steps.done.index("compare 20") > max(
        Steps.done.index(step) for step in ("aws", "sources None", "common-crawl None")
    ), "the prices are compared once every lane is over"
    assert (fill.ended, fill.inserted, fill.compared, fill.matched) == (1, 19, 7, 42)
    assert fill.language_model
    assert not fill.failures


async def test_the_aws_archive_is_read_only_for_aws() -> None:
    await PriceHistoryRun(runner()).run([AZURE])

    assert "aws" not in Steps.done
    assert f"wayback {[AZURE]}" in Steps.done


async def test_the_lanes_run_at_once() -> None:
    Steps.common_crawl_started = asyncio.Event()

    fill = await PriceHistoryRun(runner()).backfill(None, set(BackfillArchive))

    assert Steps.done.index("common-crawl None") < Steps.done.index("aws"), "AWS waited for Common Crawl to start"
    assert fill.inserted == 19


async def test_a_failed_archive_is_returned_and_the_rest_of_its_lane_runs() -> None:
    Steps.wayback_error = ArchiveError("the Wayback Machine refused")

    fill = await PriceHistoryRun(runner()).backfill(None, set(BackfillArchive))

    assert fill.failures == ["The wayback backfill failed: the Wayback Machine refused"]
    assert "sources None" in Steps.done
    assert (fill.ended, fill.inserted) == (1, 17), "the failed archive counts nothing"


async def test_a_failed_step_is_returned_and_the_next_ones_run() -> None:
    Steps.survey_error = ArchiveError("the Wayback Machine did not answer")

    fill = await PriceHistoryRun(runner()).run([AWS])

    assert fill.failures == ["The archive survey failed: the Wayback Machine did not answer"]
    assert {"aws", "compare 20", "correspond"} <= set(Steps.done), "the backfill and the matching still ran"


async def test_without_api_key_nothing_is_matched() -> None:
    Steps.configured = False
    built = runner()

    fill = await PriceHistoryRun(built).run()

    built.correspond.assert_not_called()
    assert (fill.matched, fill.language_model, fill.failures) == (0, False, [])


@pytest.mark.parametrize(
    ("archives", "read"),
    [({BackfillArchive.WAYBACK}, ["wayback None"]), (set(), [])],
)
async def test_the_backfill_reads_only_the_archives_asked(
    archives: AbstractSet[BackfillArchive], read: List[str]
) -> None:
    await PriceHistoryRun(runner()).backfill(None, archives)

    assert Steps.done == [*read, f"compare {2 if read else 0}"]

from __future__ import annotations

from logging import Logger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple
from unittest.mock import AsyncMock, MagicMock

import pytest
from pytestqt.qtbot import QtBot

from crawler.enums import CrawlSource
from crawler.factory import CrawlerFactory
from crawler.runner import CatalogueRunner
from gui.crawl_worker import CrawlWorker
from models.archive.history.price_history_fill import PriceHistoryFill
from models.cloud.enums import CloudProvider
from models.cloud.prices.settings.prices_settings import PricesSettings

AWS, AZURE = CloudProvider.AWS, CloudProvider.AZURE


class FakeRun:
    """A price run which records its providers and changes one row of each."""

    providers: ClassVar[List[CloudProvider]] = []

    def __init__(self, runner: CatalogueRunner, settings: PricesSettings, logger: Optional[Logger] = None) -> None:
        self.settings = settings

    async def run(self, providers: Sequence[CloudProvider]) -> Dict[CloudProvider, Tuple[int, int]]:
        FakeRun.providers = list(providers)
        return {provider: (0, 1) for provider in providers}


class FakeHistory:
    """A fill of the price history which records its providers and returns the outcome planted."""

    providers: ClassVar[Optional[List[CloudProvider]]] = []
    outcome: ClassVar[PriceHistoryFill] = PriceHistoryFill(inserted=5, ended=2, matched=3, language_model=True)

    def __init__(self, runner: CatalogueRunner, logger: Optional[Logger] = None) -> None:
        FakeHistory.providers = []

    async def run(self, providers: Optional[List[CloudProvider]] = None) -> PriceHistoryFill:
        FakeHistory.providers = providers
        return FakeHistory.outcome


FILLED = "price history filled: 5 archived prices read, 2 ended, 3 services matched"


@pytest.fixture(autouse=True)
def history(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gui.crawl_worker.PriceHistoryRun", FakeHistory)
    monkeypatch.setattr(FakeHistory, "outcome", PriceHistoryFill(inserted=5, ended=2, matched=3, language_model=True))


class FakeCollector:
    """A price collector which records the providers curated."""

    curated: ClassVar[List[CloudProvider]] = []

    def __init__(self, storage: MagicMock, logger: Optional[Logger] = None) -> None:
        FakeCollector.curated = []

    async def curate(self, provider: CloudProvider, prefixes: Sequence[str] = ()) -> Tuple[int, int, int]:
        FakeCollector.curated.append(provider)
        return 0, 0, 0


def fake_runner() -> MagicMock:
    runner = MagicMock()
    runner.factory.CRAWLER_MAP = CrawlerFactory.CRAWLER_MAP
    runner.concurrency = 2
    runner.storage.prices.coverage = AsyncMock(
        return_value=[("EKS", True, False), ("Outposts", False, True), ("Ground Station", False, False)]
    )
    return runner


@pytest.mark.parametrize(
    ("provider", "providers", "crawled"),
    [(AWS, None, [AWS]), (None, [AWS, AZURE], [AWS, AZURE]), (None, None, list(CrawlerFactory.CRAWLER_MAP))],
)
def test_a_price_crawl_runs_the_providers_chosen(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    provider: Optional[CloudProvider],
    providers: Optional[List[CloudProvider]],
    crawled: List[CloudProvider],
) -> None:
    monkeypatch.setattr("gui.crawl_worker.PricesRun", FakeRun)
    worker = CrawlWorker(fake_runner(), provider, source=CrawlSource.PRICES, providers=providers)

    with qtbot.waitSignal(worker.succeeded, timeout=10_000) as signal, qtbot.assertNotEmitted(worker.failed):
        worker.run()

    assert FakeRun.providers == crawled
    assert FakeHistory.providers == crawled, "the history of the providers crawled is filled at once"
    assert signal.args == [f"prices of {len(crawled)} providers crawled, {len(crawled)} rows changed, then {FILLED}"]


@pytest.mark.parametrize(("provider", "filled"), [(None, None), (AWS, [AWS])])
def test_the_price_history_is_filled_alone(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    provider: Optional[CloudProvider],
    filled: Optional[List[CloudProvider]],
) -> None:
    monkeypatch.setattr("gui.crawl_worker.PricesRun", FakeRun)
    FakeRun.providers = []
    worker = CrawlWorker(fake_runner(), provider, source=CrawlSource.PRICE_HISTORY)

    with qtbot.waitSignal(worker.succeeded, timeout=10_000) as signal, qtbot.assertNotEmitted(worker.warned):
        worker.run()

    assert FakeRun.providers == [], "no price crawled"
    assert FakeHistory.providers == filled, "every provider when none is chosen"
    assert signal.args == [FILLED]


def test_the_failed_steps_of_the_fill_are_warned(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    failures = ["The archive survey failed: timeout", "The service matching failed: budget spent"]
    monkeypatch.setattr(FakeHistory, "outcome", PriceHistoryFill(failures=failures))
    worker = CrawlWorker(fake_runner(), None, source=CrawlSource.PRICE_HISTORY)

    with (
        qtbot.waitSignal(worker.warned, timeout=10_000) as warned,
        qtbot.waitSignal(worker.succeeded, timeout=10_000) as signal,
    ):
        worker.run()

    assert warned.args == ["\n".join(failures)]
    assert signal.args[0].endswith("2 steps failed")
    assert "ANTHROPIC_API_KEY" in signal.args[0], "a fill without language model says how to get one"


def test_the_price_coverage_is_reported(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gui.crawl_worker.PriceCollector", FakeCollector)
    worker = CrawlWorker(fake_runner(), AWS, source=CrawlSource.PRICE_COVERAGE)

    with qtbot.waitSignal(worker.succeeded, timeout=10_000) as signal:
        worker.run()

    assert FakeCollector.curated == [AWS]
    assert signal.args == ["price coverage: 3 live products, 1 priced, 1 stated unpriced, 1 missing (see the logs)"]


def test_a_price_crawl_without_crawler_crawls_nothing(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gui.crawl_worker.PricesRun", FakeRun)
    runner = fake_runner()
    runner.factory.CRAWLER_MAP = {}
    worker = CrawlWorker(runner, AWS, source=CrawlSource.PRICES)

    with qtbot.waitSignal(worker.succeeded, timeout=10_000) as signal, qtbot.assertNotEmitted(worker.failed):
        worker.run()

    assert "No provider with a price crawler" in str(signal.args[0])

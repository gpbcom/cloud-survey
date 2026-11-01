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
    assert signal.args == [f"prices of {len(crawled)} providers crawled, {len(crawled)} rows changed"]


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

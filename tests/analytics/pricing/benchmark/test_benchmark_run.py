from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest
from pydantic import JsonValue

from analytics.pricing.benchmark.benchmark_loader import BenchmarkLoader
from analytics.pricing.benchmark.doc.benchmark_doc_renderer import BenchmarkDocRenderer
from analytics.pricing.benchmark.history.literature_check import LiteratureCheck
from analytics.pricing.benchmark.history.storage_series_check import StorageSeriesCheck
from analytics.pricing.benchmark.price_benchmark import PriceBenchmark
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.results.benchmark_report import BenchmarkReport
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.enums import BenchmarkKind, BenchmarkSource, BenchmarkStatus
from models.pricing.evolution.evolution_config import EvolutionConfig
from storage.repositories.pricing.internals.benchmark.storage_series_parameters import StorageSeriesParameters

DATAHUB = "\n".join(
    [
        "date,provider,service,price_per_gb_usd",
        "2014-04,aws,s3-standard,0.030",
        "2016-12,aws,s3-standard,0.023",
        "2010-01,gcp,cloud-storage,0.170",
    ]
)


class FakeFetcher:
    def __init__(self, text: str) -> None:
        self.body = text

    async def text(self, url: str) -> str:
        return self.body


class FakeQueries:
    def __init__(self, series: Dict[str, List[Tuple[date, Decimal]]]) -> None:
        self.series = series
        self.asked: List[StorageSeriesParameters] = []

    async def storage_series(self, parameters: StorageSeriesParameters) -> List[Tuple[date, Decimal]]:
        self.asked.append(parameters)
        return self.series.get(parameters["provider"], [])

    async def product(self, provider: str, name: str) -> Optional[int]:
        return None


@pytest.fixture
def config() -> BenchmarkConfig:
    return BenchmarkLoader().load()


async def test_the_storage_series_are_compared_month_by_month_and_cuts_found(config: BenchmarkConfig) -> None:
    ours = [
        (date(2016, 11, 30), Decimal("0.03")),
        (date(2016, 12, 31), Decimal("0.023")),
        (date(2017, 1, 31), Decimal("0.023")),
    ]
    queries = FakeQueries({CloudProvider.AWS.value: ours})
    check = StorageSeriesCheck(FakeFetcher(DATAHUB), queries, config)  # type: ignore[arg-type]

    checks = await check.check(config.sources[BenchmarkSource.STORAGE_SERIES])

    aws = next(found for found in checks if found.key == "aws/s3-standard")
    assert [(point.label, point.ours, point.difference) for point in aws.points] == [
        ("2014-04", None, None),
        ("2016-12", Decimal("0.023"), Decimal("0.00")),
    ]
    assert aws.notes == ["Cut to 0.023 USD in 2016-12: stored from 2016-12 (+0 months)."]
    assert queries.asked[0]["since"] == date(2014, 4, 1)
    azure = next(found for found in checks if found.key == "azure/blob-storage")
    assert azure.status is BenchmarkStatus.SKIPPED


async def test_a_storage_file_without_its_columns_fails(config: BenchmarkConfig) -> None:
    check = StorageSeriesCheck(FakeFetcher("a,b\n1,2\n"), FakeQueries({}), config)  # type: ignore[arg-type]

    with pytest.raises(BenchmarkSourceError, match="column"):
        await check.check(config.sources[BenchmarkSource.STORAGE_SERIES])


def test_the_yearly_change_needs_a_year_of_points(config: BenchmarkConfig) -> None:
    check = LiteratureCheck(MagicMock(), MagicMock(), EvolutionConfig())

    assert check._yearly([(date(2017, 1, 31), 1.0), (date(2019, 1, 31), 0.64)]) == Decimal("-20.00")
    assert check._yearly([(date(2017, 1, 31), 1.0), (date(2017, 6, 30), 0.5)]) is None


async def test_a_study_without_its_service_is_skipped(config: BenchmarkConfig) -> None:
    check = LiteratureCheck(MagicMock(), FakeQueries({}), EvolutionConfig())  # type: ignore[arg-type]

    (result,) = await check.check(list(config.literature))

    assert result.status is BenchmarkStatus.SKIPPED
    assert "Amazon EC2" in result.reason


async def test_a_keyed_source_is_skipped_and_a_failing_one_reported(config: BenchmarkConfig) -> None:
    storage = MagicMock()
    fetcher: ReferenceFetcher = MagicMock()
    benchmark = PriceBenchmark(storage, config, fetcher, EvolutionConfig(), {})
    benchmark.stored.load = MagicMock(side_effect=no_load)  # type: ignore[method-assign]

    with patch.object(benchmark.readers[BenchmarkSource.EU_PRICE_INDEX], "references", side_effect=failing):
        report = await benchmark.run([BenchmarkSource.GOOGLE_BILLING, BenchmarkSource.EU_PRICE_INDEX])

    statuses = {summary.source: (summary.status, summary.reason) for summary in report.sources}
    assert statuses == {
        BenchmarkSource.GOOGLE_BILLING: (BenchmarkStatus.SKIPPED, "no API key: set GOOGLE_BILLING_API_KEY"),
        BenchmarkSource.EU_PRICE_INDEX: (BenchmarkStatus.FAILED, "HTTP 503"),
    }
    assert report.history == []
    assert "CloudPrice" in report.not_automatable


async def no_load(provider: CloudProvider) -> None:
    return None


async def failing(*arguments: JsonValue) -> None:
    raise BenchmarkSourceError("eu-price-index", "HTTP 503")


def test_the_report_and_summary_are_written(config: BenchmarkConfig) -> None:
    renderer = BenchmarkDocRenderer(config)
    results = BenchmarkReport(
        day=date(2026, 11, 3),
        sources=[
            SourceBenchmark(
                source=BenchmarkSource.EU_PRICE_INDEX,
                title="EU Cloud Price Index",
                kind=BenchmarkKind.OPEN_DATASET,
                status=BenchmarkStatus.OK,
                references=10,
                matched=8,
                same=6,
                close=1,
                far=1,
                median_abs_pct=Decimal("0.20"),
                credit="EU Cloud Price Index by MoveInfra (CC BY 4.0)",
            ),
            SourceBenchmark(
                source=BenchmarkSource.INFRACOST,
                title="Infracost",
                kind=BenchmarkKind.THIRD_PARTY,
                status=BenchmarkStatus.SKIPPED,
                reason="no API key: set INFRACOST_API_KEY",
            ),
        ],
        not_automatable={"CloudPrice": "paid key"},
    )

    document = renderer.document(results)
    summary = renderer.summary(results)
    text = "intro\n<!-- benchmark:summary:start -->\nold\n<!-- benchmark:summary:end -->\nrest\n"

    assert "| EU Cloud Price Index | open-dataset | compared | 10 | 8 | 6 | 1 | 1 | 0.20 % |" in document
    assert "skipped: no API key: set INFRACOST_API_KEY" in document
    assert "- **CloudPrice:** paid key" in document
    assert "EU Cloud Price Index by MoveInfra (CC BY 4.0)" in document
    assert "| EU Cloud Price Index | compared | 8 / 10 | 88% | 0.20 % |" in summary
    assert renderer.splice(text, renderer.SUMMARY, summary) == (
        f"intro\n<!-- benchmark:summary:start -->\n{summary}\n<!-- benchmark:summary:end -->\nrest\n"
    )
    assert renderer.splice("no markers", renderer.SUMMARY, summary) == "no markers"

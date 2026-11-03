from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from unittest.mock import MagicMock

import pytest
from pydantic import JsonValue

from analytics.pricing.benchmark.benchmark_loader import BenchmarkLoader
from analytics.pricing.benchmark.doc.benchmark_doc_renderer import BenchmarkDocRenderer
from analytics.pricing.benchmark.history.aws_version_check import AwsVersionCheck
from analytics.pricing.benchmark.history.azure_effective_check import AzureEffectiveCheck
from analytics.pricing.benchmark.history.stored_history import StoredHistory
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.results.benchmark_report import BenchmarkReport
from models.pricing.benchmark.results.dates.effective_date_check import EffectiveDateCheck
from models.pricing.benchmark.results.dates.effective_date_match import EffectiveDateMatch
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.benchmark.results.timeline.dated_benchmark import DatedBenchmark
from models.pricing.benchmark.results.timeline.timeline_check import TimelineCheck
from models.pricing.enums import BenchmarkKind, BenchmarkSource, BenchmarkStatus, DateVerdict
from storage.repositories.pricing.internals.benchmark.instance_history_parameters import InstanceHistoryParameters

Span = Tuple[str, str, Decimal, str, str, str, str, datetime, Optional[datetime]]


def moment(day: str) -> datetime:
    return datetime.fromisoformat(day).replace(tzinfo=UTC)


SPANS: List[Span] = [
    (
        "Standard_D2s_v3",
        "eastus",
        Decimal("0.110"),
        "USD",
        "k1",
        "archived-src",
        "D2s v3",
        moment("2020-10-01"),
        moment("2022-03-01"),
    ),
    (
        "Standard_D2s_v3",
        "eastus",
        Decimal("0.096"),
        "USD",
        "k1",
        "archived-src",
        "D2s v3",
        moment("2022-03-01"),
        moment("2023-01-01"),
    ),
    ("Standard_D2s_v3", "eastus", Decimal("0.096"), "USD", "k1", "api", "D2s v3", moment("2023-01-01"), None),
    ("Standard_D2s_v3", "eastus", Decimal("0.019"), "USD", "k2", "api", "D2s v3 Spot", moment("2023-01-01"), None),
]


class FakeQueries:
    def __init__(self) -> None:
        self.asked: List[InstanceHistoryParameters] = []

    async def instance_history(self, parameters: InstanceHistoryParameters) -> List[Span]:
        self.asked.append(parameters)
        return SPANS

    async def fx(self) -> Dict[str, Decimal]:
        return {"USD": Decimal(1)}


@pytest.fixture
def config() -> BenchmarkConfig:
    return BenchmarkLoader().load()


@pytest.fixture
async def history(config: BenchmarkConfig) -> StoredHistory:
    stored = StoredHistory(FakeQueries(), config)  # type: ignore[arg-type]
    await stored.load(CloudProvider.AZURE, ["eastus"], ["Standard_D2s_v3"])
    return stored


async def test_the_history_leaves_out_the_spot_rows_and_rebuilds_a_day(history: StoredHistory) -> None:
    before = history.at(CloudProvider.AZURE, moment("2021-06-01"))
    after = history.at(CloudProvider.AZURE, moment("2024-06-01"))

    assert len(history.spans[CloudProvider.AZURE]) == 3
    found = before.find(CloudProvider.AZURE, "Standard_D2s_v3", "eastus")
    assert found is not None
    assert found.price == Decimal("0.110")
    current = after.find(CloudProvider.AZURE, "d2sv3", "eastus")
    assert current is not None
    assert current.price == Decimal("0.096")


async def test_the_history_dates_the_last_run_of_a_price(history: StoredHistory) -> None:
    assert history.dates(CloudProvider.AZURE, "Standard_D2s_v3", "eastus", Decimal("0.096")) == (
        date(2022, 3, 1),
        date(2020, 10, 1),
    )
    assert history.dates(CloudProvider.AZURE, "Standard_D2s_v3", "eastus", Decimal("0.5")) == (None, date(2020, 10, 1))
    assert history.dates(CloudProvider.AZURE, "Standard_D4s_v3", "eastus", Decimal("0.096")) == (None, None)


@pytest.mark.parametrize(
    ("official", "since", "first", "verdict"),
    [
        (date(2022, 3, 1), date(2022, 3, 1), date(2020, 10, 1), DateVerdict.AGREES),
        (date(2022, 3, 1), date(2022, 4, 20), date(2020, 10, 1), DateVerdict.AGREES),
        (date(2022, 3, 1), date(2022, 9, 1), date(2020, 10, 1), DateVerdict.LATE),
        (date(2019, 3, 1), date(2020, 10, 1), date(2020, 10, 1), DateVerdict.LATER_COVERAGE),
        (date(2022, 3, 1), date(2021, 1, 1), date(2020, 10, 1), DateVerdict.EARLY),
        (date(2022, 3, 1), None, date(2020, 10, 1), DateVerdict.MISSING),
    ],
)
def test_the_date_verdicts(
    config: BenchmarkConfig, official: date, since: Optional[date], first: Optional[date], verdict: DateVerdict
) -> None:
    check = AzureEffectiveCheck(MagicMock(), config)

    assert check._verdict(official, since, first) is verdict


def test_the_days_compared_and_the_version_in_effect(config: BenchmarkConfig) -> None:
    check = AwsVersionCheck(MagicMock(), MagicMock(), MagicMock(), config)
    source = config.sources[BenchmarkSource.AWS_VERSIONS].model_copy(update={"since": date(2016, 2, 15)})
    index: JsonValue = {
        "versions": {
            "20160126001708": {
                "versionEffectiveBeginDate": "2016-01-01T00:00:00Z",
                "versionEffectiveEndDate": "2016-03-01T00:00:00Z",
            },
            "20261029175634": {"versionEffectiveBeginDate": "2026-10-01T00:00:00Z", "versionEffectiveEndDate": ""},
            "broken": {"versionEffectiveBeginDate": ""},
        }
    }

    days = check._days(source)
    versions = check._versions(index)

    assert days[:3] == [date(2016, 2, 15), date(2017, 2, 15), date(2018, 2, 15)]
    assert days[-1] <= date.today()
    assert versions == [
        (date(2016, 1, 1), date(2016, 3, 1), "20160126001708"),
        (date(2026, 10, 1), None, "20261029175634"),
    ]
    with pytest.raises(BenchmarkSourceError, match="no versions"):
        check._versions({"versions": {}})


def test_the_over_time_sections_are_written(config: BenchmarkConfig) -> None:
    summary = SourceBenchmark(
        source=BenchmarkSource.AWS_VERSIONS,
        title="AWS Price List versions (EC2)",
        kind=BenchmarkKind.OFFICIAL,
        status=BenchmarkStatus.OK,
        references=10,
        matched=8,
        same=6,
        close=0,
        far=2,
        median_abs_pct=Decimal("0.00"),
    )
    timeline = TimelineCheck(
        source=BenchmarkSource.AWS_VERSIONS,
        title="AWS Price List versions (EC2)",
        regions=["us-east-1"],
        days=[DatedBenchmark(day=date(2017, 2, 15), version="20170224022054", merged=False, summary=summary)],
    )
    late = EffectiveDateMatch(
        item="Standard_D2s_v3",
        region="eastus",
        price=Decimal("0.096"),
        currency="USD",
        official_since=date(2022, 3, 1),
        stored_since=date(2022, 9, 1),
        stored_first=date(2020, 10, 1),
        lag_months=6,
        verdict=DateVerdict.LATE,
    )
    dates = EffectiveDateCheck(source=BenchmarkSource.AZURE_EFFECTIVE, title="Azure effective dates", matches=[late])
    report = BenchmarkReport(day=date(2026, 11, 3), timelines=[timeline], dates=[dates])
    renderer = BenchmarkDocRenderer(config)

    document = renderer.document(report)
    summary_block = renderer.summary(report)

    assert "## Official sources over time" in document
    assert "| 2017-02-15 | 20170224022054 | no | 10 | 8 | 6 | 0 | 2 | 0.00 % | - |" in document
    assert "| Standard_D2s_v3 | eastus | 0.096 USD | 2022-03-01 | 2022-09-01 | 2020-10-01 | +6 months |" in document
    assert "1 official prices dated: 1 reach the stored history late." in document
    assert "the same or close for 75% to 75% of the matched prices" in summary_block
    assert "- Azure effective dates: 1 prices, 1 reach the stored history late." in summary_block

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import pytest

from analytics.pricing.benchmark.benchmark_loader import BenchmarkLoader
from analytics.pricing.benchmark.price_matcher import PriceMatcher
from analytics.pricing.benchmark.stored_prices import StoredPrices
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.enums import BenchmarkSource, MatchVerdict
from storage.repositories.pricing.internals.benchmark.instance_parameters import InstanceParameters
from storage.repositories.pricing.price_benchmark_queries import PriceBenchmarkQueries

INSTANCES: Dict[str, List[Tuple[str, str, Decimal, str, str, str, str]]] = {
    "microsoft-azure": [
        ("Standard_D2s_v3", "eastus", Decimal("0.096"), "USD", "az/d2s", "api", "D2s v3 D2s v3"),
        ("Standard_D2s_v3", "eastus", Decimal("0.0192"), "USD", "az/d2s-spot", "api", "D2s v3 Spot D2s v3 Spot"),
        ("Standard_D2s_v3", "eastus", Decimal("0.0200"), "USD", "az/d2s-low", "api", "D2s v3 Low Priority"),
        ("Standard_D4s_v3", "eastus", Decimal("0.192"), "USD", "az/d4s", "api", "D4s v3 D4s v3"),
    ],
    "scaleway": [("DEV1-S", "fr-par-1", Decimal("0.008976"), "EUR", "sw/dev1", "api", "")],
    "google-cloud-platform": [],
}
COMPONENTS = [
    ("e2", "core", "europe-west3", Decimal("0.0281037"), "USD", "gcp/e2-core", "calculator"),
    ("e2", "ram", "europe-west3", Decimal("0.00376602"), "USD", "gcp/e2-ram", "calculator"),
]


class FakeQueries:
    def __init__(self) -> None:
        self.asked: List[InstanceParameters] = []

    async def instances(self, parameters: InstanceParameters) -> List[Tuple[str, str, Decimal, str, str, str, str]]:
        self.asked.append(parameters)
        return INSTANCES.get(parameters["provider"], [])

    async def components(self, provider: str) -> List[Tuple[str, str, str, Decimal, str, str, str]]:
        return COMPONENTS if provider == CloudProvider.GCP.value else []

    async def fx(self) -> Dict[str, Decimal]:
        return {"USD": Decimal(1), "EUR": Decimal("1.08")}


def reference(
    provider: CloudProvider, item: str, region: str, price: str, **extras: Optional[Decimal]
) -> ReferencePrice:
    return ReferencePrice(
        source=BenchmarkSource.EU_PRICE_INDEX,
        provider=provider,
        item=item,
        region=region,
        unit=PriceUnit.MONTH if extras.get("rate") else PriceUnit.HOUR,
        price=Decimal(price),
        currency="EUR" if extras.get("rate") else "USD",
        usd_per_unit=extras.get("rate"),
        vcpu=extras.get("vcpu"),
        memory_gib=extras.get("memory"),
        effective=date(2026, 10, 28),
    )


@pytest.fixture
def config() -> BenchmarkConfig:
    return BenchmarkLoader().load()


@pytest.fixture
async def stored(config: BenchmarkConfig) -> StoredPrices:
    queries: PriceBenchmarkQueries = FakeQueries()  # type: ignore[assignment]
    prices = StoredPrices(queries, config)
    for provider in (CloudProvider.AZURE, CloudProvider.SCALEWAY, CloudProvider.GCP):
        await prices.load(provider)
    return prices


def test_the_comparison_name_drops_the_azure_prefix_underscores_and_spaces(stored: StoredPrices) -> None:
    assert stored.key("Standard_D2s_v3") == stored.key("d2sv3") == stored.key("D2s v3") == "d2sv3"
    assert stored.key("e2-standard-2") == "e2-standard-2"


async def test_the_spot_meters_stored_as_on_demand_are_left_out_and_counted(stored: StoredPrices) -> None:
    found = stored.find(CloudProvider.AZURE, "d2sv3", "eastus")

    assert found is not None

    assert found.price == Decimal("0.096")
    assert stored.excluded == {CloudProvider.AZURE: 2}


async def test_a_provider_is_read_once(config: BenchmarkConfig) -> None:
    queries = FakeQueries()
    prices = StoredPrices(queries, config)  # type: ignore[arg-type]

    await prices.load(CloudProvider.AZURE)
    await prices.load(CloudProvider.AZURE)

    assert len(queries.asked) == 1
    assert queries.asked[0]["label_keys"] == ["skuName", "meterName"]


async def test_the_pairs_are_picked_evenly_with_their_stored_names(stored: StoredPrices) -> None:
    assert stored.pairs(CloudProvider.AZURE, 1) == [("Standard_D2s_v3", "eastus")]
    assert stored.pairs(CloudProvider.AZURE, 5) == [("Standard_D2s_v3", "eastus"), ("Standard_D4s_v3", "eastus")]
    assert stored.pairs(CloudProvider.GCP, 5) == [], "machine components are never asked"


async def test_an_hourly_price_is_compared_as_a_monthly_euro_price_at_the_source_rate(
    stored: StoredPrices, config: BenchmarkConfig
) -> None:
    matcher = PriceMatcher(config, stored)
    source = config.sources[BenchmarkSource.EU_PRICE_INDEX]

    same = matcher.match(
        reference(CloudProvider.SCALEWAY, "DEV1-S", "fr-par-1", "6.55", rate=Decimal("1.1133")), source
    )
    usd = matcher.match(
        reference(CloudProvider.AZURE, "Standard_D2s_v3", "eastus", "63.00", rate=Decimal("1.12")), source
    )

    assert same.verdict is MatchVerdict.SAME
    assert same.ours == Decimal("6.552480")
    assert usd.ours == (Decimal("0.096") * 730 / Decimal("1.12")).quantize(Decimal("0.000001"))
    assert usd.verdict is MatchVerdict.CLOSE


async def test_a_google_machine_is_rebuilt_from_its_family_components(
    stored: StoredPrices, config: BenchmarkConfig
) -> None:
    matcher = PriceMatcher(config, stored)
    source = config.sources[BenchmarkSource.VANTAGE]

    match = matcher.match(
        reference(CloudProvider.GCP, "e2-standard-2", "europe-west3", "0.0863356", vcpu=Decimal(2), memory=Decimal(8)),
        source,
    )
    missing = matcher.match(
        reference(CloudProvider.GCP, "n2-standard-2", "europe-west3", "0.1", vcpu=Decimal(2), memory=Decimal(8)), source
    )

    assert match.stored is not None

    assert match.stored.rebuilt
    assert match.stored.sku_key == "gcp/e2-core + gcp/e2-ram"
    assert match.verdict is MatchVerdict.SAME
    assert missing.verdict is MatchVerdict.MISSING


@pytest.mark.parametrize(
    ("price", "verdict"),
    [
        ("0.096", MatchVerdict.SAME),
        ("0.0964", MatchVerdict.SAME),
        ("0.1", MatchVerdict.CLOSE),
        ("0.2", MatchVerdict.FAR),
    ],
)
async def test_the_verdict_follows_the_tolerances(
    stored: StoredPrices, config: BenchmarkConfig, price: str, verdict: MatchVerdict
) -> None:
    match = PriceMatcher(config, stored).match(
        reference(CloudProvider.AZURE, "Standard_D2s_v3", "eastus", price), config.sources[BenchmarkSource.VANTAGE]
    )

    assert match.verdict is verdict


async def test_the_summary_counts_and_lists_the_farthest_prices(stored: StoredPrices, config: BenchmarkConfig) -> None:
    matcher = PriceMatcher(config, stored)
    source = config.sources[BenchmarkSource.VANTAGE]
    matches = [
        matcher.match(reference(CloudProvider.AZURE, "Standard_D2s_v3", "eastus", "0.096"), source),
        matcher.match(reference(CloudProvider.AZURE, "Standard_D4s_v3", "eastus", "0.25"), source),
        matcher.match(reference(CloudProvider.AZURE, "Standard_D8s_v3", "eastus", "0.384"), source),
    ]

    summary = matcher.summarise(BenchmarkSource.VANTAGE, source, matches, ["A note."])

    assert (summary.references, summary.matched, summary.same, summary.close, summary.far) == (3, 2, 1, 0, 1)
    assert summary.median_abs_pct == Decimal("11.60")
    assert [match.reference.item for match in summary.outliers] == ["Standard_D4s_v3"]
    assert summary.notes[-1] == "A note."

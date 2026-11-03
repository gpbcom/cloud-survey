from __future__ import annotations

from decimal import Decimal
from typing import Dict

import pytest
from pydantic import JsonValue, ValidationError

from analytics.pricing.benchmark.benchmark_loader import BenchmarkLoader
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.config.literature_figure import LiteratureFigure
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.config.storage_series_map import StorageSeriesMap
from models.pricing.benchmark.config.stored_filter import StoredFilter
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.benchmark.prices.stored_item_price import StoredItemPrice
from models.pricing.benchmark.results.history_point import HistoryPoint
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.enums import BenchmarkKind, BenchmarkSource, BenchmarkStatus, MatchVerdict
from models.pricing.exception import InvalidPricingValueError

SOURCE: Dict[str, JsonValue] = {
    "kind": "official",
    "title": "Azure Retail Prices API",
    "urls": {"prices": "https://prices.azure.com/api/retail/prices"},
    "licence": "public",
}


def reference(**changes: JsonValue) -> ReferencePrice:
    fields: Dict[str, JsonValue] = {
        "source": "azure-retail",
        "provider": "microsoft-azure",
        "item": "Standard_D2s_v3",
        "region": "eastus",
        "unit": "hour",
        "price": "0.096",
        "currency": "USD",
    }
    return ReferencePrice.model_validate({**fields, **changes})


def stored() -> StoredItemPrice:
    return StoredItemPrice(
        provider=CloudProvider.AZURE,
        item="d2sv3",
        region="eastus",
        price=Decimal("0.096"),
        currency="USD",
        sku_key="DZH318Z0BQPS/0001",
        source_kind="api",
    )


def test_the_shipped_configuration_names_every_source() -> None:
    config = BenchmarkLoader().load()

    assert set(config.sources) == set(BenchmarkSource)
    assert config.sources[BenchmarkSource.INFRACOST].key_env == "INFRACOST_API_KEY"
    assert config.sources[BenchmarkSource.GOOGLE_BILLING].key_env == "GOOGLE_BILLING_API_KEY"
    assert {series.key for series in config.storage_series} == {
        "aws/s3-standard",
        "gcp/cloud-storage",
        "azure/blob-storage",
    }
    assert config.literature[0].annual_change_pct == Decimal(-20)
    assert "CloudPrice" in config.not_automatable


@pytest.mark.parametrize(
    "changes",
    [
        {"urls": {}},
        {"urls": {"prices": "not a url"}},
        {"key_env": "lower_case"},
        {"regions": ["eastus", "eastus"]},
        {"regions": [""]},
        {"exclude": "(unclosed"},
        {"notes": [""]},
    ],
)
def test_a_malformed_source_is_refused(changes: Dict[str, JsonValue]) -> None:
    with pytest.raises(ValidationError, match="malformed"):
        ReferenceSourceConfig.model_validate({**SOURCE, **changes})


def test_a_source_reads_its_defaults() -> None:
    source = ReferenceSourceConfig.model_validate(SOURCE)

    assert source.kind is BenchmarkKind.OFFICIAL
    assert source.hours_per_month == Decimal(730)
    assert source.key_env is None


@pytest.mark.parametrize(
    "changes",
    [{"os": "linux"}, {"os": [""]}, {"absent": [""]}, {"label_keys": "skuName"}, {"exclude": "[a-"}],
)
def test_a_malformed_stored_filter_is_refused(changes: Dict[str, JsonValue]) -> None:
    with pytest.raises(ValidationError, match="malformed"):
        StoredFilter.model_validate(changes)


@pytest.mark.parametrize(
    "changes",
    [{"key": "AWS/S3"}, {"services": []}, {"regions": [" "]}, {"pattern": "(open"}],
)
def test_a_malformed_storage_series_is_refused(changes: Dict[str, JsonValue]) -> None:
    fields: Dict[str, JsonValue] = {
        "key": "aws/s3-standard",
        "title": "S3",
        "provider": "amazon-web-services",
        "services": ["AmazonS3"],
        "regions": ["us-east-1"],
        "units": ["gib-month"],
        "pattern": "^TimedStorage",
    }
    with pytest.raises(ValidationError):
        StorageSeriesMap.model_validate({**fields, **changes})


@pytest.mark.parametrize("changes", [{"reference": "193"}, {"end_year": 2001}, {"end_year": "2017"}])
def test_a_malformed_study_is_refused(changes: Dict[str, JsonValue]) -> None:
    fields: Dict[str, JsonValue] = {
        "reference": "[193]",
        "title": "Hedonic pricing of AWS",
        "provider": "amazon-web-services",
        "product": "Amazon EC2",
        "start_year": 2008,
        "end_year": 2017,
        "annual_change_pct": -20,
    }
    with pytest.raises(ValidationError, match="malformed"):
        LiteratureFigure.model_validate({**fields, **changes})


@pytest.mark.parametrize(
    "changes",
    [{"same_pct": 5, "close_pct": 1}, {"cache_dir": "/tmp/cache"}, {"output_dir": "../out"}, {"not_automatable": []}],
)
def test_a_malformed_benchmark_is_refused(changes: Dict[str, JsonValue]) -> None:
    with pytest.raises(ValidationError, match="malformed"):
        BenchmarkConfig.model_validate(changes)


@pytest.mark.parametrize(
    "changes",
    [{"currency": "usd"}, {"unit": "gib-month"}, {"item": " "}, {"price": "0"}, {"price": "-1"}],
)
def test_a_malformed_reference_price_is_refused(changes: Dict[str, JsonValue]) -> None:
    with pytest.raises(ValidationError):
        reference(**changes)


def test_a_reference_price_keeps_its_unit_and_trims_its_names() -> None:
    price = reference(item=" Standard_D2s_v3 ", unit="month")

    assert price.item == "Standard_D2s_v3"
    assert price.unit is PriceUnit.MONTH


@pytest.mark.parametrize("changes", [{"item": "D2s v3"}, {"item": "D2SV3"}, {"currency": "EURO"}])
def test_a_malformed_stored_price_is_refused(changes: Dict[str, JsonValue]) -> None:
    with pytest.raises(ValidationError):
        StoredItemPrice.model_validate({**stored().model_dump(), **changes})


def test_a_match_is_missing_exactly_without_a_stored_price() -> None:
    assert PriceMatch(reference=reference(), verdict=MatchVerdict.MISSING).stored is None
    with pytest.raises(ValidationError, match="missing exactly"):
        PriceMatch(reference=reference(), verdict=MatchVerdict.SAME)
    with pytest.raises(ValidationError, match="missing exactly"):
        PriceMatch(reference=reference(), stored=stored(), verdict=MatchVerdict.MISSING)


def test_the_benchmark_results_check_their_texts() -> None:
    with pytest.raises(ValidationError):
        SourceBenchmark(
            source=BenchmarkSource.VANTAGE,
            title="Vantage",
            kind=BenchmarkKind.THIRD_PARTY,
            status=BenchmarkStatus.OK,
            notes=[""],
        )
    with pytest.raises(ValidationError):
        HistoryPoint(label=" ", reference=Decimal(1))


def test_the_model_error_names_the_value() -> None:
    error = InvalidPricingValueError("currency", "usd", "an ISO 4217 code")

    assert "usd" in str(error)

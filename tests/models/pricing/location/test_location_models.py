from __future__ import annotations

from typing import Dict, List

import pytest
import yaml
from pydantic import ValidationError

from conf import CONF_DIR
from models.cloud.enums import CloudProvider
from models.markets.field_check import RawValue
from models.pricing.enums import WorldArea
from models.pricing.exception import (
    InvalidCountryLocationError,
    InvalidProviderRegionsError,
    InvalidRegionCatalogError,
    InvalidRegionGuessError,
    InvalidRegionLocationError,
)
from models.pricing.location.country_location import CountryLocation
from models.pricing.location.provider_regions import ProviderRegions
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.location.region_guess import RegionGuess
from models.pricing.location.region_location import RegionLocation

FRANCE: Dict[str, RawValue] = {
    "code": "FR",
    "name": " France ",
    "latitude": 48.86,
    "longitude": 2.35,
    "jurisdiction": "eu",
    "area": "europe",
}
PARIS: Dict[str, RawValue] = {
    "code": "eu-west-3",
    "country": "fr",
    "city": "Paris",
    "latitude": 48.86,
    "longitude": 2.35,
}


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


class TestCountryLocation:
    def test_a_country_is_read_lower_case_and_trimmed(self) -> None:
        country = CountryLocation.model_validate(FRANCE)

        assert (country.code, country.name, country.area) == ("fr", "France", WorldArea.EUROPE)

    @pytest.mark.parametrize(
        ("field", "value"),
        [("code", "FRA"), ("jurisdiction", 3), ("name", ""), ("latitude", 91), ("longitude", -181), ("area", "moon")],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            CountryLocation.model_validate({**FRANCE, field: value})

        assert errors_of(caught.value) == [InvalidCountryLocationError.__name__]


class TestRegionLocation:
    def test_a_region_defaults_to_one_zone_and_no_opening_year(self) -> None:
        region = RegionLocation.model_validate(PARIS)

        assert (region.zones, region.launched) == (1, None)

    def test_a_numeric_code_is_read_as_a_text(self) -> None:
        assert RegionLocation.model_validate({**PARIS, "code": 3}).code == "3"

    @pytest.mark.parametrize(
        ("field", "value"),
        [("country", "France"), ("city", ""), ("zones", 0), ("zones", 1.5), ("launched", 1999), ("latitude", "x")],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            RegionLocation.model_validate({**PARIS, field: value})

        assert errors_of(caught.value) == [InvalidRegionLocationError.__name__]


class TestRegionGuess:
    def test_a_guess_keeps_its_pattern_untouched(self) -> None:
        place = {key: value for key, value in PARIS.items() if key != "code"}
        guess = RegionGuess.model_validate({**place, "pattern": "hong ?kong"})
        assert guess.pattern == "hong ?kong"

    def test_an_invalid_regular_expression_is_rejected(self) -> None:
        with pytest.raises(ValidationError) as caught:
            RegionGuess.model_validate({"pattern": "(", "country": "fr", "city": "x", "latitude": 0, "longitude": 0})

        assert errors_of(caught.value) == [InvalidRegionGuessError.__name__]


class TestProviderRegions:
    def test_the_regions_areas_and_sites_are_read(self) -> None:
        regions = ProviderRegions.model_validate(
            {"provider": "ovh-cloud", "regions": [PARIS], "areas": {"lz.eu": "europe"}, "sites": [" eu-west-3 "]}
        )

        assert regions.provider is CloudProvider.OVH
        assert regions.areas == {"lz.eu": WorldArea.EUROPE}
        assert regions.sites == ["eu-west-3"]

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("provider", "nowhere-cloud"),
            ("regions", [PARIS, PARIS]),
            ("regions", "eu-west-3"),
            ("areas", {"eu": "moon"}),
            ("sites", "eu-west-3"),
        ],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            ProviderRegions.model_validate({"provider": "scaleway", field: value})

        assert InvalidProviderRegionsError.__name__ in errors_of(caught.value)


class TestRegionCatalog:
    def test_the_shipped_catalogue_is_valid(self) -> None:
        with (CONF_DIR / "prices" / "regions.yaml").open(encoding="utf-8") as file:
            catalog = RegionCatalog.model_validate(yaml.safe_load(file))

        aws = catalog.of(CloudProvider.AWS)
        assert aws is not None
        assert any(region.code == "eu-west-3" for region in aws.regions)
        assert catalog.country("FR") is not None
        assert catalog.of(CloudProvider.AWS) is aws

    def test_a_region_in_a_country_not_listed_is_rejected(self) -> None:
        with pytest.raises(ValidationError) as caught:
            RegionCatalog.model_validate({"providers": [{"provider": "scaleway", "regions": [PARIS]}]})

        assert errors_of(caught.value) == [InvalidRegionCatalogError.__name__]

    def test_a_country_listed_twice_is_rejected(self) -> None:
        with pytest.raises(ValidationError) as caught:
            RegionCatalog.model_validate({"countries": [FRANCE, FRANCE]})

        assert errors_of(caught.value) == [InvalidRegionCatalogError.__name__]

    def test_a_provider_not_curated_has_no_regions(self) -> None:
        assert RegionCatalog().of(CloudProvider.AWS) is None
        assert RegionCatalog().country("fr") is None

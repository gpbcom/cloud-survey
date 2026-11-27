from __future__ import annotations

# Standard Library Imports.
import math
import re
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import Redundancy, ResidencyRule, WorldArea
from models.pricing.location.country_location import CountryLocation
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.location.region_location import RegionLocation

type RegionGroup = Tuple[RegionLocation, List[str]]


class RegionLocator:
    """Place the providers' regions, and pick the regions a company would use from its location.

    Attributes:
        EARTH_KM (ClassVar[float]): The mean radius of the Earth, in km.
        GLOBAL (ClassVar[str]): The region of a price applying in every region.
        PREFIX (ClassVar[int]): The fewest characters of a curated code a stored code may start with.
        catalog (RegionCatalog): Where the countries and the curated regions are.
        logger (Logger): The locator logger.

    Notes:
        - A stored code is placed by the curated region of that code, else by the longest curated code it starts
          with (`us-east-1-bos-1` is `us-east-1`, IBM's `eu-es-315021` is `eu-es`), else by the first guess its name
          matches (Gcore's `Frankfurt-2`), else not at all (it is then only kept when every region is).
        - A price named `global` applies in every region of the provider priced on its own (a worldwide service
          such as DNS). A provider pricing only `global` (every region alike) is placed at its sites, else at its
          curated regions, else at its headquarters.
        - The regions chosen are the stored codes of the curated regions picked, so that a region priced per zone
          (Scaleway's `fr-par-1`, `fr-par-2`) is read whole.
    """

    EARTH_KM: ClassVar[float] = 6371.0
    GLOBAL: ClassVar[str] = "global"
    PREFIX: ClassVar[int] = 3

    def __init__(self, catalog: RegionCatalog, logger: Optional[Logger] = None) -> None:
        """Initialize the locator.

        Args:
            catalog (RegionCatalog): Where the countries and the curated regions are.
            logger (Optional[Logger]): The locator logger.
        """
        self.catalog = catalog
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _distance(self, company: CountryLocation, region: RegionLocation) -> float:
        """Measure the great-circle distance between a company and a region.

        Args:
            company (CountryLocation): Where the company is.
            region (RegionLocation): The region.

        Returns:
            float: The distance, in km.
        """
        lat1, lon1, lat2, lon2 = map(
            math.radians, (company.latitude, company.longitude, region.latitude, region.longitude)
        )
        half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
        return 2 * self.EARTH_KM * math.asin(min(1.0, math.sqrt(half)))

    def _global_sites(self, provider: CloudProvider) -> List[RegionLocation]:
        """Get where a provider's prices named `global` apply.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            List[RegionLocation]: Its sites, else its curated regions, else its headquarters (empty when unknown).
        """
        regions = self.catalog.of(provider)
        if regions is not None and regions.regions:
            sites = [region for region in regions.regions if not regions.sites or region.code in regions.sites]
            return sites or list(regions.regions)
        home = self.catalog.country(provider.country.value)
        if home is None:
            return []
        return [
            RegionLocation(
                code=self.GLOBAL, country=home.code, city=home.name, latitude=home.latitude, longitude=home.longitude
            )
        ]

    def _locate(self, provider: CloudProvider, code: str) -> Optional[RegionLocation]:
        """Place a stored region code.

        Args:
            provider (CloudProvider): The provider.
            code (str): The region, as the prices name it.

        Returns:
            Optional[RegionLocation]: Its curated region (or guess), `None` when it cannot be placed.
        """
        regions = self.catalog.of(provider)
        curated = list(regions.regions) if regions is not None else []
        exact = next((region for region in curated if region.code == code), None)
        if exact is not None:
            return exact
        prefixes = [region for region in curated if len(region.code) >= self.PREFIX and code.startswith(region.code)]
        if prefixes:
            return max(prefixes, key=lambda region: len(region.code))
        guess = next((guess for guess in self.catalog.guesses if re.search(guess.pattern, code, re.IGNORECASE)), None)
        if guess is None:
            return None
        return RegionLocation(
            code=code, country=guess.country, city=guess.city, latitude=guess.latitude, longitude=guess.longitude
        )

    def _groups(self, provider: CloudProvider, codes: Sequence[str]) -> List[RegionGroup]:
        """Group the stored codes of a provider by the curated region they are placed in.

        Args:
            provider (CloudProvider): The provider.
            codes (Sequence[str]): Its stored region codes.

        Returns:
            List[RegionGroup]: Each region placed and its stored codes (`global` joining every site).
        """
        groups: Dict[str, RegionGroup] = {}
        for code in codes:
            place = self._locate(provider, code) if code != self.GLOBAL else None
            if place is not None:
                groups.setdefault(f"{place.code}|{place.city}", (place, []))[1].append(code)
        unplaced = [code for code in codes if code != self.GLOBAL and self._locate(provider, code) is None]
        if unplaced:
            self.logger.warning(
                "%d stored regions of %s cannot be placed (e.g. %s): add them to regions.yaml.",
                len(unplaced),
                provider.value,
                ", ".join(unplaced[:3]),
            )
        if self.GLOBAL in codes:
            if groups:
                for _, members in groups.values():
                    members.append(self.GLOBAL)
            else:
                for site in self._global_sites(provider):
                    groups.setdefault(f"{site.code}|{site.city}", (site, [self.GLOBAL]))
        return list(groups.values())

    def _allowed(self, place: RegionLocation, company: CountryLocation, rule: ResidencyRule) -> bool:
        """Say whether a company may host its data in a region.

        Args:
            place (RegionLocation): The region.
            company (CountryLocation): Where the company is.
            rule (ResidencyRule): Where its data may be hosted.

        Returns:
            bool: Whether the region meets the rule.
        """
        match rule:
            case ResidencyRule.COUNTRY:
                return place.country == company.code
            case ResidencyRule.JURISDICTION:
                country = self.catalog.country(place.country)
                return country is not None and country.jurisdiction == company.jurisdiction
            case _:
                return True

    def _label(self, picked: List[Tuple[float, RegionGroup]], company: Optional[CountryLocation]) -> str:
        """Describe the regions picked.

        Args:
            picked (List[Tuple[float, RegionGroup]]): The distance and group of each region picked.
            company (Optional[CountryLocation]): Where the company is.

        Returns:
            str: E.g. `eu-west-3 (Paris, 0 km)`.
        """
        parts = [
            f"{place.code} ({place.city}{f', {distance:,.0f} km' if company else ''})"
            for distance, (place, _) in picked
        ]
        return " + ".join(parts)

    ############################
    # Publicly Exposed Methods #
    ############################

    def locate(self, provider: CloudProvider, code: str) -> Optional[RegionLocation]:
        """Place a stored region code.

        Args:
            provider (CloudProvider): The provider.
            code (str): The region, as the prices name it.

        Returns:
            Optional[RegionLocation]: Its curated region (or guess), `None` when it cannot be placed.
        """
        return self._locate(provider, code)

    def area(self, provider: CloudProvider, code: str) -> Optional[WorldArea]:
        """Get the area of the world of a stored region code (its region group).

        Args:
            provider (CloudProvider): The provider.
            code (str): The region.

        Returns:
            Optional[WorldArea]: The area, `None` when the code cannot be placed (or is `global`).
        """
        regions = self.catalog.of(provider)
        if regions is not None and code in regions.areas:
            return regions.areas[code]
        place = self._locate(provider, code)
        country = self.catalog.country(place.country) if place is not None else None
        return country.area if country is not None else None

    def choose(
        self,
        provider: CloudProvider,
        codes: Sequence[str],
        company: Optional[CountryLocation],
        rule: ResidencyRule,
        redundancy: Redundancy = Redundancy.SINGLE_ZONE,
        override: Sequence[str] = (),
        year: Optional[int] = None,
    ) -> RegionChoice:
        """Pick the regions a company would use at a provider.

        Args:
            provider (CloudProvider): The provider.
            codes (Sequence[str]): Its stored region codes.
            company (Optional[CountryLocation]): Where the company is, `None` for no location (every region).
            rule (ResidencyRule): Where its data may be hosted.
            redundancy (Redundancy): How redundant the deployment is.
            override (Sequence[str]): The regions a person picked (curated or stored codes), replacing the location.
            year (Optional[int]): The year of the prices, leaving out the regions opened later (`None` for today).

        Returns:
            RegionChoice: The stored codes priced, nearest first, or why the provider is not eligible.
        """
        groups = self._groups(provider, codes)
        if override:
            chosen = [group for group in groups if group[0].code in override or set(group[1]) & set(override)]
            stored = [code for _, members in chosen for code in members]
            if not stored and self.GLOBAL in codes and any(self._locate(provider, code) for code in override):
                self.logger.debug(
                    "%s prices %s as global: its global prices apply.", provider.value, ", ".join(override)
                )
                return RegionChoice(
                    provider=provider, regions=[self.GLOBAL], label=" + ".join(override), overridden=True
                )
            if not stored:
                self.logger.info("None of the regions picked at %s is priced.", provider.value)
                return RegionChoice(provider=provider, overridden=True, reason="None of the regions picked is priced.")
            return RegionChoice(
                provider=provider,
                regions=stored,
                label=" + ".join(place.code for place, _ in chosen),
                zones=max(place.zones for place, _ in chosen),
                overridden=True,
            )
        open_groups = [group for group in groups if year is None or (group[0].launched or 0) <= year]
        if company is None or rule == ResidencyRule.ANYWHERE:
            if not open_groups:
                return RegionChoice(provider=provider, reason="No region open yet.")
            return RegionChoice(
                provider=provider,
                regions=[code for _, members in open_groups for code in members],
                label=f"every region ({len(open_groups)})",
                zones=max(place.zones for place, _ in open_groups),
            )
        allowed = sorted(
            (
                (self._distance(company, place), (place, members))
                for place, members in open_groups
                if self._allowed(place, company, rule)
            ),
            key=lambda pair: pair[0],
        )
        if not allowed:
            reason = f"No region {'open ' if year else ''}meets the rule {rule.value} for {company.name}."
            self.logger.info("%s not eligible: %s", provider.value, reason)
            return RegionChoice(provider=provider, reason=reason)
        match redundancy:
            case Redundancy.MULTI_ZONE:
                allowed = [pair for pair in allowed if pair[1][0].zones >= 2]
                picked = allowed[:1]
            case Redundancy.MULTI_REGION:
                picked = allowed[:2] if len(allowed) >= 2 else []
            case _:
                picked = allowed[:1]
        if not picked:
            return RegionChoice(
                provider=provider, reason=f"No region allowed supports a {redundancy.value} deployment."
            )
        opened = [place.launched for _, (place, _) in picked if place.launched is not None]
        choice = RegionChoice(
            provider=provider,
            regions=[code for _, (_, members) in picked for code in members],
            label=self._label(picked, company),
            distance_km=round(picked[0][0], 1),
            zones=picked[0][1][0].zones,
            opened=max(opened) if opened else None,
        )
        self.logger.debug("%s: %s chosen for a company in %s.", provider.value, choice.label, company.name)
        return choice

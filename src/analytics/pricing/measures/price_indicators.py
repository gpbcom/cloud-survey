from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from statistics import median
from typing import Dict, List, Optional, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider, GeoBloc
from models.pricing.data.monthly_value import MonthlyValue
from models.pricing.data.pricing_data import PricingData
from models.pricing.results.indicators.bloc_prices import BlocPrices
from models.pricing.results.indicators.provider_prices import ProviderPrices


class PriceIndicators:
    """Measure, per provider and per bloc, how transparent and how high its prices are, as of its latest month.

    Attributes:
        logger (Logger): The measure logger.

    Notes:
        - Transparency: the share of the live catalogue products with a public price, and the share stated
          without one (sold on quote, included in another service, or not public).
        - Compute: the median on-demand price of a vCPU-hour of a plain virtual machine, in US dollars, at the
          provider's latest month. Egress: the median over its regions of the first paid tier of internet egress.
        - A bloc's shares pool its providers' products, and its prices are the medians of its providers' prices.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the measure.

        Args:
            logger (Optional[Logger]): The measure logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _latest(self, values: List[MonthlyValue]) -> Dict[CloudProvider, Tuple[date, List[MonthlyValue]]]:
        """Group each provider's values of its latest month.

        Args:
            values (List[MonthlyValue]): The monthly values.

        Returns:
            Dict[CloudProvider, Tuple[date, List[MonthlyValue]]]: The latest month of each provider, and its values
                then (one per region for the egress).
        """
        latest: Dict[CloudProvider, Tuple[date, List[MonthlyValue]]] = {}
        for value in values:
            found = latest.get(value.provider)
            if found is None or value.month > found[0]:
                latest[value.provider] = (value.month, [value])
            elif value.month == found[0]:
                found[1].append(value)
        self.logger.debug("%d monthly values reduced to the latest month of %d providers.", len(values), len(latest))
        return latest

    ############################
    # Publicly Exposed Methods #
    ############################

    def providers(self, data: PricingData) -> List[ProviderPrices]:
        """Measure each provider.

        Args:
            data (PricingData): What was read.

        Returns:
            List[ProviderPrices]: One row per provider with a catalogue or a price, in provider order.
        """
        coverage = {row.provider: row for row in data.coverage}
        compute, egress = self._latest(data.compute), self._latest(data.egress)
        rows: List[ProviderPrices] = []
        for provider in CloudProvider:
            counted, machines, regions = coverage.get(provider), compute.get(provider), egress.get(provider)
            if counted is None and machines is None and regions is None:
                continue
            products = counted.products if counted else 0
            rows.append(
                ProviderPrices(
                    provider=provider,
                    products=products,
                    priced=counted.priced / products if counted and products else None,
                    quote=counted.stated / products if counted and products else None,
                    compute=machines[1][0].value if machines else None,
                    machines=machines[1][0].count if machines else 0,
                    egress=median(value.value for value in regions[1]) if regions else None,
                    regions=len(regions[1]) if regions else 0,
                    free_tiers=data.free_tiers.get(provider, 0),
                    month=machines[0] if machines else regions[0] if regions else None,
                )
            )
        self.logger.debug("Price indicators of %d providers measured.", len(rows))
        return rows

    def blocs(self, providers: List[ProviderPrices]) -> List[BlocPrices]:
        """Pool the providers of each bloc.

        Args:
            providers (List[ProviderPrices]): The indicators of each provider.

        Returns:
            List[BlocPrices]: One row per bloc with a provider, in bloc order.
        """
        rows: List[BlocPrices] = []
        for bloc in GeoBloc:
            members = [row for row in providers if row.provider.bloc is bloc]
            if not members:
                continue
            products = sum(row.products for row in members)
            counted = [row for row in members if row.priced is not None]
            computes = [row.compute for row in members if row.compute is not None]
            egresses = [row.egress for row in members if row.egress is not None]
            rows.append(
                BlocPrices(
                    bloc=bloc,
                    providers=len(members),
                    products=products,
                    priced=sum((row.priced or 0) * row.products for row in counted) / products if products else None,
                    quote=sum((row.quote or 0) * row.products for row in counted) / products if products else None,
                    compute=median(computes) if computes else None,
                    egress=median(egresses) if egresses else None,
                )
            )
        if not rows:
            self.logger.warning("No provider measured: no bloc pooled.")
        self.logger.debug("Price indicators of %d blocs pooled from %d providers.", len(rows), len(providers))
        return rows

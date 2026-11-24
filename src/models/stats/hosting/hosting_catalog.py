from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import MarketRegion
from models.stats.hosting.host_mapping import HostMapping


class HostingCatalog(BaseModel):
    """What the Webhosting.info crawler reads.

    Attributes:
        countries (Dict[str, MarketRegion]): The market of each country code of the tables.
        hosts (List[HostMapping]): The name-server domains of the crawled providers.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    countries: Dict[str, MarketRegion] = Field(default_factory=dict, description="The market of each country code.")
    hosts: List[HostMapping] = Field(default_factory=list, description="The name-server domains of the providers.")

    def mapping_of(self, host: str) -> Optional[HostMapping]:
        """Get the mapping of a name-server domain.

        Args:
            host (str): The domain, as the tables print it.

        Returns:
            Optional[HostMapping]: Its mapping, `None` for a host of no crawled provider.
        """
        return next((mapping for mapping in self.hosts if mapping.host == host), None)

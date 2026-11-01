from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.archive.enums import ArchiveName
from models.archive.survey.archive_survey_row import ArchiveSurveyRow
from models.archive.survey.offer_versions import OfferVersions
from models.cloud.enums import CloudProvider


class ArchiveSurvey(BaseModel):
    """What the archives hold of the past prices: the Internet Archive's captures and the AWS Price List versions.

    Attributes:
        surveyed_on (Optional[date]): The day of the survey, `None` before the first one.
        rows (List[ArchiveSurveyRow]): One row per target and archive, in the order of the configuration (the Internet
            Archive rows, then the Common Crawl rows).
        offers_on (Optional[date]): The day the AWS Price List archive was surveyed, `None` before.
        offers (List[OfferVersions]): The versions of every offer of the AWS Price List archive, by offer code.
    """

    model_config = ConfigDict(frozen=True)

    surveyed_on: Optional[date] = Field(default=None, description="The day of the survey.")
    rows: List[ArchiveSurveyRow] = Field(default_factory=list, description="One row per target.")
    offers_on: Optional[date] = Field(default=None, description="The day the AWS archive was surveyed.")
    offers: List[OfferVersions] = Field(default_factory=list, description="The versions of every AWS offer.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def providers(self) -> List[CloudProvider]:
        """List the providers surveyed.

        Returns:
            List[CloudProvider]: Each provider once, in provider order.
        """
        surveyed = {row.provider for row in self.rows}
        return [provider for provider in CloudProvider if provider in surveyed]

    def of(self, provider: CloudProvider, archive: ArchiveName = ArchiveName.WAYBACK) -> List[ArchiveSurveyRow]:
        """Get the rows of a provider in an archive.

        Args:
            provider (CloudProvider): The provider.
            archive (ArchiveName): The archive, the Internet Archive by default.

        Returns:
            List[ArchiveSurveyRow]: Its rows, in the order of the configuration.
        """
        return [row for row in self.rows if row.provider is provider and row.archive is archive]

    def earliest(self, provider: CloudProvider) -> Optional[date]:
        """Get a provider's earliest capture.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            Optional[date]: The earliest Internet Archive capture of any of its targets, `None` without any.
        """
        firsts = [row.first for row in self.of(provider) if row.first is not None]
        return min(firsts) if firsts else None

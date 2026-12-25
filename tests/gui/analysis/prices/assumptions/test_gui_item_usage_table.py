from __future__ import annotations

from decimal import Decimal

from PyQt6.QtWidgets import QComboBox, QDoubleSpinBox
from pytestqt.qtbot import QtBot

from conftest import ASSUMPTIONS_PROFILE
from gui.analysis.prices.assumptions.item_usage_table import ItemUsageTable
from models.cloud.enums import UsageDriver
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions


class TestItemUsageTable:
    def test_a_driver_and_a_count_become_the_item_usage(self, qtbot: QtBot) -> None:
        table = ItemUsageTable()
        qtbot.addWidget(table)
        table.set_profile(ASSUMPTIONS_PROFILE)
        driver, count = table.cellWidget(0, 3), table.cellWidget(0, 4)
        assert isinstance(driver, QComboBox)
        assert isinstance(count, QDoubleSpinBox)

        driver.setCurrentIndex(driver.findData(UsageDriver.INSTANCES.value))
        count.setValue(2)
        table.set_own(0, UsageAssumptions(uptime=0.4))

        servers, api = table.usage_items()
        assert servers.usage is not None
        assert (servers.usage.driver, servers.usage.count) == (UsageDriver.INSTANCES, Decimal(2))
        assert servers.usage.assumptions == UsageAssumptions(uptime=0.4)
        assert api.usage is not None
        assert api.usage.driver is UsageDriver.USERS

    def test_a_plain_fixed_item_keeps_no_usage(self, qtbot: QtBot) -> None:
        table = ItemUsageTable()
        qtbot.addWidget(table)
        table.set_profile(ASSUMPTIONS_PROFILE)

        assert table.usage_items()[0].usage is None

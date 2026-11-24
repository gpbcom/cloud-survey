from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy
import pytest
from numpy.typing import NDArray
from pydantic import JsonValue
from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QImage

from crawler.stats.charts.chart_reader import ChartReader
from models.cloud.enums import MarketPlayer
from models.stats.charts.chart_spec import ChartSpec
from models.stats.charts.enums import ChartKind

AMAZON, ORACLE, IBM = MarketPlayer.AMAZON, MarketPlayer.ORACLE, MarketPlayer.IBM
RED, BLUE, ORANGE, NEAR_ORANGE = (200, 0, 0), (0, 0, 200), (252, 153, 3), (252, 102, 3)
WIDTH, HEIGHT = 400, 300

type Canvas = NDArray[numpy.uint8]


def canvas() -> Canvas:
    return numpy.full((HEIGHT, WIDTH, 3), 255, numpy.uint8)


def png(pixels: Canvas) -> bytes:
    data = pixels.tobytes()
    image = QImage(data, pixels.shape[1], pixels.shape[0], pixels.shape[1] * 3, QImage.Format.Format_RGB888)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    return buffer.data().data()


def hexa(color: Tuple[int, int, int]) -> str:
    return f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}"


def spec(**fields: JsonValue) -> ChartSpec:
    base: Dict[str, JsonValue] = {
        "article": "an-article",
        "image": "chart.png",
        "vintage": "2020Q4",
        "size": [WIDTH, HEIGHT],
    }
    return ChartSpec.model_validate({**base, **fields})


def draw_line(pixels: Canvas, color: Tuple[int, int, int], rows: List[Optional[int]], left: int, step: int) -> None:
    for index, row in enumerate(rows[:-1]):
        following = rows[index + 1]
        if row is None or following is None:
            continue
        for x in range(left + index * step, left + (index + 1) * step + 1):
            y = round(row + (following - row) * (x - left - index * step) / step)
            pixels[y - 1 : y + 2, x] = color


def trend(series: Dict[MarketPlayer, Tuple[int, int, int]]) -> ChartSpec:
    return spec(
        kind="trend",
        first="2020Q1",
        last="2020Q4",
        x_axis=[[0, 50], [1, 350]],
        y_axis=[[40, 40], [0, 240]],
        series={player: hexa(color) for player, color in series.items()},
    )


class TestTrend:
    def test_a_line_gives_its_value_at_each_quarter(self) -> None:
        pixels = canvas()
        draw_line(pixels, RED, [90, 95, 100, 105], 50, 100)

        found = ChartReader().read(png(pixels), trend({ORACLE: RED}))

        assert found[("2020Q1", ORACLE)] == pytest.approx(30, abs=0.3)
        assert found[("2020Q4", ORACLE)] == pytest.approx(27, abs=0.3)
        assert len(found) == 4

    def test_two_near_colours_stay_apart(self) -> None:
        pixels = canvas()
        draw_line(pixels, ORANGE, [90, 90, 90, 90], 50, 100)
        draw_line(pixels, NEAR_ORANGE, [200, 200, 200, 200], 50, 100)

        found = ChartReader().read(png(pixels), trend({AMAZON: ORANGE, MarketPlayer.ALIBABA: NEAR_ORANGE}))

        assert found[("2020Q2", AMAZON)] == pytest.approx(30, abs=0.3)
        assert found[("2020Q2", MarketPlayer.ALIBABA)] == pytest.approx(8, abs=0.3)

    def test_a_hidden_line_is_a_gap(self) -> None:
        pixels = canvas()
        draw_line(pixels, RED, [90, 90, None, None], 50, 100)

        found = ChartReader().read(png(pixels), trend({ORACLE: RED}))

        assert ("2020Q4", ORACLE) not in found

    def test_a_logo_of_the_same_colour_beside_the_line_is_not_a_point(self) -> None:
        pixels = canvas()
        draw_line(pixels, RED, [150, 150, 150, 150], 50, 100)
        pixels[147:153, 248:253] = (255, 255, 255)
        pixels[100:104, 246:255] = RED

        found = ChartReader().read(png(pixels), trend({ORACLE: RED}))

        assert ("2020Q3", ORACLE) not in found, "a spike away from its neighbours"
        assert ("2020Q2", ORACLE) in found

    def test_a_steady_slope_is_not_a_spike(self) -> None:
        pixels = canvas()
        draw_line(pixels, RED, [100, 103, 106, 109], 50, 100)

        assert len(ChartReader().read(png(pixels), trend({ORACLE: RED}))) == 4


class TestBars:
    def test_a_share_axis_gives_the_width(self) -> None:
        pixels = canvas()
        pixels[40:60, 50:250] = BLUE
        pixels[80:100, 50:150] = BLUE

        found = ChartReader().read(
            png(pixels),
            spec(
                kind="bars",
                period="2017Q2",
                x_axis=[[0, 50], [30, 350]],
                series={AMAZON: hexa(BLUE), IBM: hexa(BLUE)},
                rows={AMAZON: 50, IBM: 90},
            ),
        )

        assert found[("2017Q2", AMAZON)] == pytest.approx(20)
        assert found[("2017Q2", IBM)] == pytest.approx(10)

    def test_a_revenue_axis_gives_a_share_of_the_market(self) -> None:
        pixels = canvas()
        pixels[40:60, 50:250] = BLUE

        found = ChartReader().read(
            png(pixels),
            spec(
                kind="bars",
                period="2013Q2",
                market_bn=2.0,
                x_axis=[[0, 50], [1000, 350]],
                series={AMAZON: hexa(BLUE)},
                rows={AMAZON: 50},
            ),
        )

        assert found[("2013Q2", AMAZON)] == pytest.approx(200 / 300 * 1000 / 2000 * 100)

    def test_text_over_a_bar_is_bridged_and_a_far_panel_is_not_the_bar(self) -> None:
        pixels = canvas()
        pixels[40:60, 50:150] = BLUE
        pixels[40:60, 90:95] = (255, 255, 255)
        pixels[40:60, 300:320] = BLUE

        found = ChartReader().read(
            png(pixels),
            spec(
                kind="bars",
                period="2017Q2",
                x_axis=[[0, 50], [30, 350]],
                series={AMAZON: hexa(BLUE)},
                rows={AMAZON: 50},
            ),
        )

        assert found[("2017Q2", AMAZON)] == pytest.approx(10)


class TestBubbles:
    def spec(self) -> ChartSpec:
        return spec(
            kind="bubbles", period="2017Q1", tolerance=45, x_axis=[[0, 50], [30, 350]], seeds={ORACLE: [100, 100]}
        )

    def test_the_center_gives_the_share(self) -> None:
        pixels = canvas()
        pixels[90:111, 90:111] = RED

        found = ChartReader().read(png(pixels), self.spec())

        assert found[("2017Q1", ORACLE)] == pytest.approx(5)

    def test_a_bubble_touching_another_is_left_out(self) -> None:
        pixels = canvas()
        pixels[90:111, 90:161] = RED

        assert ChartReader().read(png(pixels), self.spec()) == {}


class TestPie:
    def test_a_wedge_gives_its_share_of_the_circle(self) -> None:
        pixels = canvas()
        rows, columns = numpy.indices((HEIGHT, WIDTH))
        angles = numpy.mod(numpy.arctan2(rows - 150, columns - 200), 2 * numpy.pi)
        inside = (rows - 150) ** 2 + (columns - 200) ** 2 <= 100**2
        pixels[inside & (angles < numpy.pi / 2)] = RED
        pixels[inside & (angles >= numpy.pi / 2) & (angles < numpy.pi)] = BLUE

        found = ChartReader().read(
            png(pixels),
            spec(
                kind="pie",
                period="2013Q1",
                center=[200, 150],
                radius=80,
                tolerance=20,
                series={ORACLE: hexa(RED), IBM: hexa(BLUE)},
            ),
        )

        assert found[("2013Q1", ORACLE)] == pytest.approx(25, abs=0.5)
        assert found[("2013Q1", IBM)] == pytest.approx(25, abs=0.5)


class TestSafety:
    def test_an_image_of_another_size_is_not_read(self) -> None:
        pixels = numpy.full((100, 100, 3), 255, numpy.uint8)

        assert ChartReader().read(png(pixels), trend({ORACLE: RED})) == {}

    def test_something_else_than_an_image_is_not_read(self) -> None:
        assert ChartReader().read(b"<html>not an image</html>", trend({ORACLE: RED})) == {}

    def test_an_implausible_share_is_left_out(self) -> None:
        pixels = canvas()
        pixels[40:60, 50:345] = BLUE

        found = ChartReader().read(
            png(pixels),
            spec(
                kind="bars",
                period="2017Q2",
                x_axis=[[0, 50], [90, 350]],
                series={AMAZON: hexa(BLUE)},
                rows={AMAZON: 50},
            ),
        )

        assert found == {}


class TestMarketLine:
    def test_the_line_gives_the_size_of_each_quarter(self) -> None:
        pixels = canvas()
        draw_line(pixels, BLUE, [240, 200, 160, 120], 50, 100)

        found = ChartReader().market(
            png(pixels),
            spec(
                kind=ChartKind.MARKET_LINE.value,
                first="2013Q1",
                last="2013Q4",
                x_axis=[[0, 50], [1, 350]],
                y_axis=[[6, 40], [0, 240]],
                market_color=hexa(BLUE),
            ),
        )

        assert found["2013Q1"] == pytest.approx(0, abs=0.1)
        assert found["2013Q4"] == pytest.approx(3.6, abs=0.1)

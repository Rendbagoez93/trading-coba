"""Tests for idx_watchlist.pricing."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from idx_watchlist.config import load_settings
from idx_watchlist.pricing import (
    break_even,
    lot_cost,
    net_return,
    price_limits,
    round_to_tick,
    tick_size,
)

FORECAST = date(2026, 12, 23)


@pytest.fixture(scope="module")
def s():
    return load_settings(Path(__file__).parent / "fixtures" / "config.toml")


@pytest.mark.parametrize(
    ("price", "size"),
    [(199, 1), (200, 2), (499, 2), (500, 5), (1995, 5), (2000, 10), (4990, 10), (5000, 25)],
)
def test_tick_size(s, price, size):
    assert tick_size(price, s) == size


def test_tick_size_above_the_table(s):
    with pytest.raises(ValueError, match="1000000"):
        tick_size(1_000_000, s)


@pytest.mark.parametrize(
    ("price", "up", "expected"),
    [
        ("256.5", False, 256),
        ("176.7", True, 177),
        ("199.5", True, 200),  # lands on the boundary of the Rp2 band
        ("500.5", False, 500),
        ("186", True, 186),
        ("186", False, 186),
    ],
)
def test_round_to_tick(s, price, up, expected):
    assert round_to_tick(Decimal(price), up, s) == expected


def test_lot_cost(s):
    # 104,500 x 1.001815
    assert lot_cost(1045, s) == pytest.approx(104_689.67, abs=0.005)


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        (1000, 1005),  # 1,004.64
        (1045, 1050),  # 1,049.85
        (199, 200),  # 199.92, tick 1
        (200, 202),  # 200.93, tick 2
        (4990, 5025),  # 5,013.17, tick 25 after crossing 5,000
    ],
)
def test_break_even(s, entry, expected):
    assert break_even(entry, s) == expected


@pytest.mark.parametrize(("gross", "expected"), [(0.006, 0.001351), (0, -0.004622)])
def test_net_return(s, gross, expected):
    assert net_return(gross, s) == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize(
    ("close", "ara", "arb"),
    [
        (10, 11, 9),  # Rp1 either way
        (14, 18, 13),  # 18.9 down, 14 - 1
        (15, 20, 14),  # 20.25 down, 13.95 up
        (190, 256, 177),  # 256.5 down with tick 2, 176.7 up
        (200, 270, 186),  # both exact
        (202, 252, 188),  # 252.5 down with tick 2, 187.86 up with tick 1
        (1045, 1305, 975),  # 1,306.25 down, 971.85 up
        (5000, 6250, 4650),  # both exact
        (5025, 6025, 4680),  # 6,030 down with tick 25, 4,673.25 up with tick 10
    ],
)
def test_price_limits(s, close, ara, arb):
    assert price_limits(close, FORECAST, s) == (ara, arb)


def test_price_limits_on_the_last_valid_day(s):
    assert price_limits(1045, date(2026, 12, 31), s) == (1305, 975)


def test_price_limits_after_they_expire(s):
    assert price_limits(1045, date(2027, 1, 1), s) is None


def test_price_limits_above_the_highest_tier(s):
    with pytest.raises(ValueError, match="1000001"):
        price_limits(1_000_001, FORECAST, s)


def test_numpy_prices_are_accepted(s):
    # Prices read with pandas arrive as numpy numbers.
    close = np.int64(1045)

    assert price_limits(close, FORECAST, s) == (1305, 975)
    assert break_even(close, s) == 1050
    assert lot_cost(close, s) == pytest.approx(104_689.67, abs=0.005)

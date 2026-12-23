"""Tests for idx_watchlist.volatility."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from idx_watchlist.config import load_settings
from idx_watchlist.features import add_features
from idx_watchlist.screen import rejection_counts, screen
from idx_watchlist.volatility import add_volatility, filter_volatility
from tests.fixtures.builders import make_row

SETTINGS = load_settings(Path(__file__).parent / "fixtures" / "config.toml")
DAY_1 = date(2026, 12, 14)


def day_number(number: int) -> date:
    return date.fromordinal(DAY_1.toordinal() + number)


def history(returns: list[float], code: str = "ABCD") -> list[dict]:
    """One row per day for one stock, oldest first."""
    return [
        {"date": day_number(index), "Kode Saham": code, "ret": ret}
        for index, ret in enumerate(returns)
    ]


def volatilities(rows: list[dict], settings=SETTINGS) -> list[float]:
    return add_volatility(pd.DataFrame(rows), settings)["volatility"].tolist()


def stage_row(code: str = "ABCD", **changes) -> dict:
    """A row as `filter_volatility` receives it: screened, with volatility added."""
    row = {
        "date": DAY_1,
        "Kode Saham": code,
        "passed_screen": True,
        "reject_reason": "",
        "volume_surge": 2.0,
        "volatility": 0.02,
    }
    row.update(changes)
    return row


def filtered(*rows: dict, settings=SETTINGS) -> pd.DataFrame:
    return filter_volatility(pd.DataFrame(rows), settings)


# add_volatility


@pytest.mark.parametrize(
    ("returns", "expected"),
    [
        pytest.param([0.01, -0.02, 0.015, 0.045], 0.02622, id="root of 0.00275 / 4"),
        pytest.param([0.02], 0.02, id="one day"),
        pytest.param([0.01] * 19 + [0.03], 0.012166, id="EWMA from day 20"),
        pytest.param([0.03] + [0.0] * 19, 0.016666, id="EWMA starts at the first r squared"),
    ],
)
def test_volatility_on_the_last_day(returns, expected):
    assert volatilities(history(returns))[-1] == pytest.approx(expected, abs=5e-6)


def test_each_day_has_its_own_trailing_value():
    values = volatilities(history([0.01, -0.03]))

    assert values == pytest.approx([0.01, np.sqrt((0.0001 + 0.0009) / 2)])


def test_the_day_before_ewma_starts_is_a_plain_average():
    values = volatilities(history([0.03] + [0.0] * 18))

    assert values[-1] == pytest.approx(np.sqrt(0.0009 / 19))


def test_ewma_settings_are_used():
    s = replace(SETTINGS, ewma_lambda=0.5, min_days_for_ewma=2)

    assert volatilities(history([0.01, 0.03]), s)[-1] == pytest.approx(np.sqrt(0.0005))


def test_a_blank_return_is_not_a_day_and_keeps_the_value():
    returns = [0.01] * 10 + [np.nan] + [0.01] * 9 + [0.03]

    values = volatilities(history(returns))

    assert values[10] == pytest.approx(0.01)  # carried over from the day before
    assert values[-1] == pytest.approx(0.012166, abs=5e-6)  # same as without the blank


def test_a_blank_return_does_not_count_towards_the_ewma_days():
    values = volatilities(history([np.nan] + [0.03] + [0.0] * 18))

    assert values[-1] == pytest.approx(np.sqrt(0.0009 / 19))


def test_no_usable_return_yet_gives_a_blank():
    values = volatilities(history([np.nan, np.nan, 0.02]))

    assert np.isnan(values[:2]).all()
    assert values[2] == pytest.approx(0.02)


def test_changing_the_next_day_leaves_earlier_values_unchanged():
    returns = [0.01, -0.02, 0.015, 0.045] * 6
    changed = returns[:-1] + [0.20]

    before = volatilities(history(returns))
    after = volatilities(history(changed))

    assert after[:-1] == before[:-1]
    assert after[-1] != before[-1]


def test_two_stocks_do_not_affect_each_other():
    first = history([0.01, -0.02, 0.015, 0.045], "AAAA")
    second = history([0.20, -0.20, 0.20, -0.20], "BBBB")
    mixed = [row for pair in zip(first, second) for row in pair]

    table = add_volatility(pd.DataFrame(mixed), SETTINGS)

    assert table.loc[table["Kode Saham"] == "AAAA", "volatility"].tolist() == volatilities(first)
    assert table.loc[table["Kode Saham"] == "BBBB", "volatility"].tolist() == volatilities(second)


def test_the_input_does_not_need_to_be_sorted_or_change():
    rows = pd.DataFrame(history([0.01, -0.02, 0.015, 0.045]))
    shuffled = rows.iloc[[3, 0, 2, 1]]
    before = shuffled.copy()

    table = add_volatility(shuffled, SETTINGS)

    pd.testing.assert_frame_equal(shuffled, before)
    assert table.index.tolist() == [3, 0, 2, 1]
    pd.testing.assert_frame_equal(table.sort_index(), add_volatility(rows, SETTINGS))


# filter_volatility


@pytest.mark.parametrize(("ret", "passes"), [(0.0149, False), (0.0150, True), (0.0151, True)])
def test_the_threshold_on_one_day(ret, passes):
    rows = [{**stage_row(), "ret": ret}]

    table = filter_volatility(add_volatility(pd.DataFrame(rows), SETTINGS), SETTINGS)

    assert table["passed_volatility"].tolist() == [passes]
    assert table["reject_reason"].tolist() == ["" if passes else "volatility below minimum"]


def test_the_threshold_comes_from_the_settings():
    table = filtered(stage_row(), settings=replace(SETTINGS, min_volatility_pct=2.5))

    assert table["passed_volatility"].tolist() == [False]


def test_a_blank_volatility_fails_with_its_own_reason():
    table = filtered(stage_row(volatility=np.nan))

    assert table["passed_volatility"].tolist() == [False]
    assert table["reject_reason"].tolist() == ["no usable return for volatility"]


def test_the_reason_is_only_added_to_rows_that_passed_stage_1():
    screened_out = {"passed_screen": False, "reject_reason": "value below minimum"}

    table = filtered(
        stage_row("AAAA", volatility=0.01),
        stage_row("BBBB", volatility=0.01, **screened_out),
        stage_row("CCCC", volatility=0.03, **screened_out),
    )

    assert table["passed_volatility"].tolist() == [False, False, True]
    assert table["reject_reason"].tolist() == [
        "volatility below minimum",
        "value below minimum",
        "value below minimum",
    ]
    assert table["passed_screen"].tolist() == [True, False, False]


def test_a_row_passing_both_stages_without_a_volume_surge_is_counted():
    table = filtered(
        stage_row("AAAA", volume_surge=np.nan),
        stage_row("BBBB", volume_surge=np.nan, volatility=0.01),
        stage_row("CCCC", volume_surge=np.nan, passed_screen=False, reject_reason="x"),
        stage_row("DDDD"),
    )

    assert table["passed_volatility"].tolist() == [True, False, True, True]
    assert table["reject_reason"].tolist() == [
        "fewer than 3 previous days",
        "volatility below minimum",
        "x",
        "",
    ]
    assert rejection_counts(table, DAY_1)["fewer than 3 previous days"] == 1


def test_the_number_of_previous_days_comes_from_the_settings():
    s = replace(SETTINGS, min_volume_days=5)

    table = filtered(stage_row(volume_surge=np.nan), settings=s)

    assert table["reject_reason"].tolist() == ["fewer than 5 previous days"]


def test_a_second_reason_is_appended_with_the_separator():
    table = filtered(stage_row(volatility=0.01, reject_reason="earlier reason"))

    assert table["reject_reason"].tolist() == ["earlier reason; volatility below minimum"]


def test_filter_volatility_does_not_change_its_input():
    rows = pd.DataFrame([stage_row(volatility=0.01), stage_row("WXYZ", volume_surge=np.nan)])
    before = rows.copy()

    filter_volatility(rows, SETTINGS)

    pd.testing.assert_frame_equal(rows, before)


# The pipeline up to stage 2


def test_workflow_example_uses_days_that_failed_the_screener():
    """Workflow section 4: three earlier days, then the example row."""
    earlier = {"Volume": 15_000_000, "entry_open": 1000.0}
    rows = [
        {**make_row("ABCD", Penutupan=1010, Nilai=1, **earlier), "date": day_number(0)},
        {**make_row("ABCD", Penutupan=980, Nilai=1, **earlier), "date": day_number(1)},
        {**make_row("ABCD", Penutupan=1015, Nilai=1, **earlier), "date": day_number(2)},
        {**make_row("ABCD"), "entry_open": 1000.0, "date": day_number(3)},
    ]

    table = screen(add_features(pd.DataFrame(rows), SETTINGS), SETTINGS)
    table = filter_volatility(add_volatility(table, SETTINGS), SETTINGS)
    last = table.iloc[-1]

    assert table["passed_screen"].tolist() == [False, False, False, True]
    assert last["volume_surge"] == pytest.approx(2.0)
    assert last["volatility"] == pytest.approx(0.02622, abs=5e-6)
    assert bool(last["passed_volatility"]) is True
    assert last["reject_reason"] == ""

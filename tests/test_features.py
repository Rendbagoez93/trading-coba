"""Tests for idx_watchlist.features."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from idx_watchlist.config import load_settings
from idx_watchlist.features import FEATURE_COLUMNS, add_features, add_target
from tests.fixtures.builders import make_row

SETTINGS = load_settings(Path(__file__).parent / "fixtures" / "config.toml")
DAY_1 = date(2026, 12, 14)
DAY_2 = date(2026, 12, 15)
DAY_3 = date(2026, 12, 16)


def day_number(number: int) -> date:
    return date.fromordinal(DAY_1.toordinal() + number)


def kept_row(day: date = DAY_1, code: str = "ABCD", **changes) -> dict:
    """A row as `load` returns it, with `date` and `entry_open`."""
    return {"date": day, "entry_open": 1000.0, **make_row(code, **changes)}


def history(volumes: list[int], code: str = "ABCD") -> list[dict]:
    """One row per day for one stock, oldest first."""
    return [kept_row(day_number(index), code, Volume=v) for index, v in enumerate(volumes)]


def features(rows: list[dict]) -> pd.DataFrame:
    return add_features(pd.DataFrame(rows), SETTINGS)


def targets(rows: list[dict], dates, gaps=()) -> dict:
    """(date, code) -> target."""
    table = add_target(pd.DataFrame(rows), dates, frozenset(gaps))
    return {(row["date"], row["Kode Saham"]): row["target"] for row in table.to_dict("records")}


# Ratios


def test_feature_columns_are_the_five_ratios():
    assert FEATURE_COLUMNS == (
        "ret",
        "day_range",
        "close_position",
        "volume_surge",
        "foreign_flow",
    )


def test_workflow_example_row():
    row = features([kept_row()]).iloc[0]

    assert row["ret"] == pytest.approx(0.045)
    assert row["day_range"] == pytest.approx(0.065)
    assert row["close_position"] == pytest.approx(0.76923, abs=1e-5)  # 50 / 65
    assert row["foreign_flow"] == pytest.approx(0.10)


def test_volume_surge_is_today_over_the_average_of_previous_days():
    table = features(history([10_000_000, 15_000_000, 20_000_000, 30_000_000]))

    assert table["volume_surge"].iloc[-1] == pytest.approx(2.0)


def test_volume_surge_is_blank_with_only_two_previous_days():
    table = features(history([10_000_000, 15_000_000, 30_000_000]))

    assert table["volume_surge"].isna().all()


def test_volume_surge_uses_only_the_last_20_previous_days():
    table = features(history([1_000] + [100] * 20 + [300]))

    assert table["volume_surge"].iloc[-1] == pytest.approx(3.0)


def test_volume_window_and_minimum_come_from_the_settings():
    s = replace(SETTINGS, volume_window=2, min_volume_days=1)
    table = add_features(pd.DataFrame(history([100, 200, 400, 900])), s)

    assert np.isnan(table["volume_surge"].iloc[0])
    assert table["volume_surge"].iloc[1:].tolist() == pytest.approx([2.0, 400 / 150, 3.0])


def test_volume_surge_uses_only_the_same_stocks_rows():
    other = history([999_000_000] * 4, code="WXYZ")
    table = features(history([100, 100, 100, 300]) + other)

    assert table.loc[table["Kode Saham"] == "ABCD", "volume_surge"].iloc[-1] == pytest.approx(3.0)


def test_high_equal_to_low_gives_close_position_a_half():
    row = features([kept_row(Tertinggi=1000, Terendah=1000, Penutupan=1000)]).iloc[0]

    assert row["close_position"] == 0.5


def test_zero_sebelumnya_gives_blanks():
    row = features([kept_row(Sebelumnya=0)]).iloc[0]

    assert np.isnan(row["ret"])
    assert np.isnan(row["day_range"])


def test_zero_volume_gives_blanks():
    table = features(history([0, 0, 0, 0]))

    assert table["foreign_flow"].isna().all()
    assert table["volume_surge"].isna().all()


def test_add_features_does_not_change_its_input():
    rows = pd.DataFrame(history([100, 200, 300, 400]))
    before = rows.copy()

    add_features(rows, SETTINGS)

    pd.testing.assert_frame_equal(rows, before)


def test_the_input_does_not_need_to_be_sorted():
    rows = pd.DataFrame(history([10, 15, 20, 30, 45]))
    shuffled = rows.iloc[[3, 0, 4, 2, 1]]

    table = add_features(shuffled, SETTINGS)

    assert table.index.tolist() == [3, 0, 4, 2, 1]
    pd.testing.assert_frame_equal(table.sort_index(), add_features(rows, SETTINGS))


# Target


def test_target_is_the_next_days_open_to_close():
    rows = [kept_row(DAY_1), kept_row(DAY_2, entry_open=1050.0, Penutupan=1065)]

    assert targets(rows, [DAY_1, DAY_2])[DAY_1, "ABCD"] == pytest.approx(0.0142857, abs=1e-7)


def test_target_is_blank_without_an_open_price_the_next_day():
    rows = [kept_row(DAY_1), kept_row(DAY_2, entry_open=np.nan)]

    assert np.isnan(targets(rows, [DAY_1, DAY_2])[DAY_1, "ABCD"])


def test_target_does_not_skip_to_a_later_row():
    rows = [kept_row(DAY_1), kept_row(DAY_2, "WXYZ"), kept_row(DAY_3)]

    assert np.isnan(targets(rows, [DAY_1, DAY_2, DAY_3])[DAY_1, "ABCD"])


def test_no_target_across_a_gap():
    rows = [kept_row(day, code) for day in (DAY_1, DAY_2, DAY_3) for code in ("ABCD", "WXYZ")]

    result = targets(rows, [DAY_1, DAY_2, DAY_3], gaps={DAY_2})

    assert np.isnan(result[DAY_1, "ABCD"])
    assert np.isnan(result[DAY_1, "WXYZ"])
    assert result[DAY_2, "ABCD"] == pytest.approx(0.045)


def test_the_latest_day_has_no_target():
    rows = [kept_row(DAY_1), kept_row(DAY_2)]

    assert np.isnan(targets(rows, [DAY_1, DAY_2])[DAY_2, "ABCD"])


def test_target_comes_from_the_same_stock_in_any_row_order():
    rows = [
        kept_row(DAY_2, "WXYZ", entry_open=200.0, Penutupan=190),
        kept_row(DAY_1, "ABCD"),
        kept_row(DAY_2, "ABCD", entry_open=1000.0, Penutupan=1100),
        kept_row(DAY_1, "WXYZ"),
    ]

    result = targets(rows, [DAY_2, DAY_1])

    assert result[DAY_1, "ABCD"] == pytest.approx(0.10)
    assert result[DAY_1, "WXYZ"] == pytest.approx(-0.05)


def test_add_target_does_not_change_its_input():
    rows = pd.DataFrame([kept_row(DAY_1), kept_row(DAY_2)])
    before = rows.copy()

    add_target(rows, [DAY_1, DAY_2], frozenset())

    pd.testing.assert_frame_equal(rows, before)


# Look-ahead


def test_changing_the_next_day_leaves_earlier_ratios_unchanged():
    days = [day_number(index) for index in range(6)]
    changed_day = days[-1]
    rows = pd.DataFrame(history([10, 15, 20, 30, 45, 50]))
    changed = rows.copy()
    on_changed = changed["date"] == changed_day
    for column in (
        "Sebelumnya",
        "Open Price",
        "First Trade",
        "Tertinggi",
        "Terendah",
        "Penutupan",
        "Volume",
        "Nilai",
        "Foreign Buy",
        "Foreign Sell",
        "entry_open",
    ):
        changed.loc[on_changed, column] *= 10
    # A uniform factor cancels out in the price ratios, and every day here is otherwise the
    # same. These uneven changes make all five ratios differ, so a leak of any one shows.
    changed.loc[on_changed, "Penutupan"] += 100
    changed.loc[on_changed, "Tertinggi"] += 300
    changed.loc[on_changed, "Foreign Buy"] *= 2

    before = add_features(rows, SETTINGS)
    after = add_features(changed, SETTINGS)

    ratios = list(FEATURE_COLUMNS)
    earlier = before["date"] < changed_day
    pd.testing.assert_frame_equal(after.loc[earlier, ratios], before.loc[earlier, ratios])
    difference = (after.loc[~earlier, ratios] - before.loc[~earlier, ratios]).abs()
    assert (difference > 0.001).all().all()

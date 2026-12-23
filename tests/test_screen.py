"""Tests for idx_watchlist.screen."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from idx_watchlist.config import load_settings
from idx_watchlist.screen import rank_candidates, rejection_counts, screen
from tests.fixtures.builders import make_row

SETTINGS = load_settings(Path(__file__).parent / "fixtures" / "config.toml")
DAY_1 = date(2026, 12, 14)
DAY_2 = date(2026, 12, 15)


def kept_row(code: str = "ABCD", day: date = DAY_1, **changes) -> dict:
    return {"date": day, **make_row(code, **changes)}


def screened(*rows: dict, settings=SETTINGS) -> pd.DataFrame:
    return screen(pd.DataFrame(rows), settings)


def test_workflow_example_row_passes():
    row = screened(kept_row()).iloc[0]

    assert bool(row["passed_screen"]) is True
    assert row["reject_reason"] == ""


@pytest.mark.parametrize(
    ("column", "passes", "fails", "reason"),
    [
        ("Nilai", 10_000_000_000, 9_999_999_999, "value below minimum"),
        ("Frekuensi", 1000, 999, "frequency below minimum"),
        ("Penutupan", 100, 99, "price below minimum"),
        ("Penutupan", 9975, 10_000, "one lot not affordable"),
    ],
)
def test_each_filter_at_its_boundary(column, passes, fails, reason):
    table = screened(kept_row("PASS", **{column: passes}), kept_row("FAIL", **{column: fails}))

    assert table["passed_screen"].tolist() == [True, False]
    assert table["reject_reason"].tolist() == ["", reason]


def test_excluded_symbol():
    settings = replace(SETTINGS, exclude_symbols=("WXYZ",))

    table = screened(kept_row("ABCD"), kept_row("WXYZ"), settings=settings)

    assert table["passed_screen"].tolist() == [True, False]
    assert table["reject_reason"].tolist() == ["", "excluded symbol"]


@pytest.mark.parametrize(
    "setting",
    [
        {"min_value_idr": 40_000_000_000},
        {"min_frequency": 5000},
        {"min_price": 2000},
        {"capital_idr": 100_000},
        {"lot_size": 1000},
        {"buy_pct": 900.0},
    ],
)
def test_thresholds_come_from_the_settings(setting):
    table = screened(kept_row(), settings=replace(SETTINGS, **setting))

    assert table["passed_screen"].tolist() == [False]


def test_a_row_failing_two_filters_shows_both_reasons():
    row = screened(kept_row(Nilai=1, Frekuensi=1)).iloc[0]

    assert row["reject_reason"] == "value below minimum; frequency below minimum"


def test_every_rejected_row_has_a_reason_and_no_passing_row_does():
    table = screened(
        kept_row("AAAA"),
        kept_row("BBBB", Nilai=1),
        kept_row("CCCC", Frekuensi=1),
        kept_row("DDDD", Penutupan=50),
        kept_row("EEEE", Penutupan=20_000),
        kept_row("FFFF"),
    )

    assert table["passed_screen"].tolist() == [True, False, False, False, False, True]
    assert (table.loc[~table["passed_screen"], "reject_reason"] != "").all()
    assert (table.loc[table["passed_screen"], "reject_reason"] == "").all()


def test_screen_does_not_change_its_input():
    rows = pd.DataFrame([kept_row(), kept_row("WXYZ", Nilai=1)])
    before = rows.copy()

    screen(rows, SETTINGS)

    pd.testing.assert_frame_equal(rows, before)


def test_rejection_counts_counts_each_reason_on_one_date():
    table = screened(
        kept_row("AAAA"),
        kept_row("BBBB", Nilai=1, Frekuensi=1),
        kept_row("CCCC", Frekuensi=1),
        kept_row("DDDD", day=DAY_2, Penutupan=50),
    )

    counts = rejection_counts(table, DAY_1)

    assert counts.to_dict() == {"frequency below minimum": 2, "value below minimum": 1}
    assert rejection_counts(table, DAY_2).to_dict() == {"price below minimum": 1}


def test_rejection_counts_is_empty_when_nothing_is_rejected():
    assert rejection_counts(screened(kept_row()), DAY_1).to_dict() == {}


# Ranking

# Code, close position, volume surge, foreign flow, volatility. Not in rank order, and
# DDDD comes before BBBB so that the code, not the input order, has to decide their tie.
FOUR_STOCKS = (
    ("DDDD", 0.2, 1.5, 0.05, 0.025),
    ("AAAA", 0.9, 2.0, 0.10, 0.030),
    ("CCCC", 0.7, 1.0, 0.00, 0.040),
    ("BBBB", 0.5, 3.0, -0.05, 0.020),
)


def candidate(
    code: str,
    close_position: float,
    volume_surge: float,
    foreign_flow: float,
    volatility: float,
    **changes,
) -> dict:
    row = {
        "date": DAY_1,
        "Kode Saham": code,
        "passed_screen": True,
        "passed_volatility": True,
        "close_position": close_position,
        "volume_surge": volume_surge,
        "foreign_flow": foreign_flow,
        "volatility": volatility,
    }
    row.update(changes)
    return row


def ranking(*extra: dict) -> list[tuple]:
    """(code, score, rank) for the four stocks plus `extra`, best first."""
    rows = [candidate(*values) for values in FOUR_STOCKS] + list(extra)
    ranked = rank_candidates(pd.DataFrame(rows), DAY_1)
    return list(zip(ranked["Kode Saham"], ranked["screener_score"], ranked["screener_rank"]))


EXPECTED = [("AAAA", 0.875, 1), ("CCCC", 0.625, 2), ("BBBB", 0.5, 3), ("DDDD", 0.5, 4)]
# Lowest of all on every input. If a row that must be left out were still ranked over,
# it would push all four stocks' ranks up and change their scores.
LOWEST = ("EEEE", 0.1, 0.5, -0.10, 0.018)


def test_ranking_of_four_stocks():
    assert ranking() == EXPECTED


@pytest.mark.parametrize("column", ["close_position", "volume_surge", "foreign_flow", "volatility"])
def test_a_stock_with_a_blank_input_is_not_ranked_and_changes_no_score(column):
    blank = candidate(*LOWEST)
    blank[column] = float("nan")

    assert ranking(blank) == EXPECTED


@pytest.mark.parametrize(
    "changes",
    [{"date": DAY_2}, {"passed_screen": False}, {"passed_volatility": False}],
)
def test_only_that_days_stocks_passing_both_stages_count(changes):
    assert ranking(candidate(*LOWEST, **changes)) == EXPECTED


def test_scores_that_are_equal_on_paper_are_ordered_by_code():
    # AAAA's ranks are 1, 3, 3, 2 and CCCC's are 3, 2, 1, 3. Both total 9 of 12, but
    # averaging the four percentiles as floats puts CCCC just above AAAA.
    rows = [
        candidate("AAAA", 0.1, 3.0, 0.3, 0.02),
        candidate("BBBB", 0.2, 1.0, 0.2, 0.01),
        candidate("CCCC", 0.3, 2.0, 0.1, 0.03),
    ]

    ranked = rank_candidates(pd.DataFrame(rows), DAY_1)

    assert ranked["Kode Saham"].tolist() == ["AAAA", "CCCC", "BBBB"]
    assert ranked["screener_score"].tolist() == [0.75, 0.75, 0.5]


def test_tied_values_share_the_average_rank():
    rows = [
        candidate("AAAA", 0.5, 2.0, 0.1, 0.02),
        candidate("BBBB", 0.5, 2.0, 0.1, 0.02),
    ]

    ranked = rank_candidates(pd.DataFrame(rows), DAY_1)

    assert ranked["screener_score"].tolist() == [0.75, 0.75]  # ranks 1.5 of 2
    assert ranked["screener_rank"].tolist() == [1, 2]


def test_no_candidates_gives_an_empty_table():
    rows = pd.DataFrame([candidate(*values, passed_screen=False) for values in FOUR_STOCKS])

    ranked = rank_candidates(rows, DAY_1)

    assert ranked.empty
    assert {"screener_score", "screener_rank"} <= set(ranked.columns)


def test_rank_candidates_does_not_change_its_input():
    rows = pd.DataFrame([candidate(*values) for values in FOUR_STOCKS])
    before = rows.copy()

    rank_candidates(rows, DAY_1)

    pd.testing.assert_frame_equal(rows, before)

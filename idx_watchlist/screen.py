"""Stage 1: screener, and the screener score that ranks what passes both stages."""

from datetime import date

import numpy as np
import pandas as pd

from idx_watchlist.config import Settings
from idx_watchlist.load import CODE
from idx_watchlist.pricing import lot_cost

# Joins the reasons of a row that fails more than one filter.
REASON_SEPARATOR = "; "
# Higher is better for all four.
SCORE_INPUTS = ("close_position", "volume_surge", "foreign_flow", "volatility")


def screen(rows: pd.DataFrame, s: Settings) -> pd.DataFrame:
    """A copy of `rows` with `passed_screen` and `reject_reason` (empty if the row passed)."""
    cost = rows["Penutupan"].map(lambda price: lot_cost(price, s))
    checks = (
        (rows["Nilai"] >= s.min_value_idr, "value below minimum"),
        (rows["Frekuensi"] >= s.min_frequency, "frequency below minimum"),
        (rows["Penutupan"] >= s.min_price, "price below minimum"),
        (cost <= s.capital_idr, "one lot not affordable"),
        (~rows[CODE].isin(s.exclude_symbols), "excluded symbol"),
    )
    failed = [np.where(passed, "", reason) for passed, reason in checks]
    reasons = pd.Series(
        [REASON_SEPARATOR.join(filter(None, of_row)) for of_row in zip(*failed)],
        index=rows.index,
        dtype=str,
    )
    return rows.assign(passed_screen=reasons == "", reject_reason=reasons)


def rank_candidates(rows: pd.DataFrame, day: date) -> pd.DataFrame:
    """The stocks of `day` that passed both stages, with score and rank, best first.

    A stock with a blank input is left out before the percentiles are calculated.
    Equal scores are ordered by code.
    """
    inputs = list(SCORE_INPUTS)
    chosen = rows[
        (rows["date"] == day)
        & rows["passed_screen"]
        & rows["passed_volatility"]
        & rows[inputs].notna().all(axis=1)
    ]
    # The average of the four percentile ranks, with one division at the end. Averaging
    # the percentiles as floats can separate scores that are equal.
    score = chosen[inputs].rank().sum(axis=1) / (len(inputs) * len(chosen))
    ranked = chosen.assign(screener_score=score).sort_values(
        ["screener_score", CODE], ascending=[False, True]
    )
    return ranked.assign(screener_rank=range(1, len(ranked) + 1))


def rejection_counts(rows: pd.DataFrame, day: date) -> pd.Series:
    """reason -> number of rows on `day` with it. A row with two reasons counts in both."""
    reasons = rows.loc[rows["date"] == day, "reject_reason"]
    return reasons[reasons != ""].str.split(REASON_SEPARATOR).explode().value_counts()

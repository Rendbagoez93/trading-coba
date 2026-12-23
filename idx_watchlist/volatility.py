"""Stage 2: volatility.

One trailing value per stock per day, from all of that stock's kept rows up to that day,
whether or not they passed the screener.
"""

import numpy as np
import pandas as pd

from idx_watchlist.config import Settings
from idx_watchlist.load import CODE
from idx_watchlist.screen import REASON_SEPARATOR

NO_VOLATILITY = "no usable return for volatility"
LOW_VOLATILITY = "volatility below minimum"


def add_volatility(rows: pd.DataFrame, s: Settings) -> pd.DataFrame:
    """A copy of `rows` with `volatility`, calculated from `ret`."""
    by_stock = rows.sort_values("date").groupby(CODE)["ret"]
    # The result keeps the sorted order. It is matched back to `rows` by index.
    return rows.assign(volatility=by_stock.transform(lambda ret: _trailing(ret, s)))


def filter_volatility(rows: pd.DataFrame, s: Settings) -> pd.DataFrame:
    """A copy of screened `rows` with `passed_volatility`, and stage 2 reasons added.

    Reasons are added only to rows that passed stage 1, so their counts show what was
    lost at stage 2. A row that passes both stages but has no volume surge cannot be
    ranked, and gets a reason for that.
    """
    blank = rows["volatility"].isna()
    passed = rows["volatility"] >= s.min_volatility_pct / 100  # False where blank
    too_new = f"fewer than {s.min_volume_days} previous days"
    note = np.select(
        [blank, ~passed, rows["volume_surge"].isna()],
        [NO_VOLATILITY, LOW_VOLATILITY, too_new],
        default="",
    )
    note = np.where(rows["passed_screen"], note, "")
    reasons = pd.Series(
        [REASON_SEPARATOR.join(filter(None, pair)) for pair in zip(rows["reject_reason"], note)],
        index=rows.index,
        dtype=str,
    )
    return rows.assign(passed_volatility=passed, reject_reason=reasons)


def _trailing(ret: pd.Series, s: Settings) -> pd.Series:
    """The volatility of one stock on each of its days, oldest first.

    Under `min_days_for_ewma` returns: root of the mean squared return. From there on:
    EWMA, started at the first squared return. A blank return is not a day: that row
    keeps the value before it.
    """
    squared = ret.dropna() ** 2
    plain = squared.expanding().mean()
    weighted = squared.ewm(alpha=1 - s.ewma_lambda, adjust=False).mean()
    days = np.arange(1, len(squared) + 1)
    variance = plain.where(days < s.min_days_for_ewma, weighted)
    return np.sqrt(variance).reindex(ret.index).ffill()

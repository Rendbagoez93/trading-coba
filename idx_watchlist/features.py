"""Model inputs and target.

Inputs for day t use data up to day t. Only `add_target` reads day t+1.
"""

from collections.abc import Collection, Sequence
from datetime import date
from itertools import pairwise

import pandas as pd

from idx_watchlist.config import Settings
from idx_watchlist.load import CODE

FEATURE_COLUMNS = ("ret", "day_range", "close_position", "volume_surge", "foreign_flow")


def add_features(rows: pd.DataFrame, s: Settings) -> pd.DataFrame:
    """A copy of `rows` with the five ratios. A ratio that cannot be calculated is blank."""
    high, low, close = rows["Tertinggi"], rows["Terendah"], rows["Penutupan"]
    previous, volume = rows["Sebelumnya"], rows["Volume"]
    spread = high - low

    return rows.assign(
        ret=_ratio(close - previous, previous),
        day_range=_ratio(spread, previous),
        close_position=_ratio(close - low, spread).mask(spread == 0, 0.5),
        volume_surge=_ratio(volume, _previous_average_volume(rows, s)),
        foreign_flow=_ratio(rows["Foreign Buy"] - rows["Foreign Sell"], volume),
    )


def add_target(rows: pd.DataFrame, dates: Sequence[date], gaps: Collection[date]) -> pd.DataFrame:
    """A copy of `rows` with `target`: the next file date's open-to-close return.

    Blank if the stock has no row or no open price on that date, or if that date
    follows a suspected missing day.
    """
    next_date = {day: after for day, after in pairwise(sorted(dates)) if after not in gaps}
    open_to_close = _ratio(rows["Penutupan"] - rows["entry_open"], rows["entry_open"])
    by_day_and_code = dict(zip(zip(rows["date"], rows[CODE]), open_to_close))
    target = [
        by_day_and_code.get((next_date.get(day), code))
        for day, code in zip(rows["date"], rows[CODE])
    ]
    return rows.assign(target=pd.Series(target, index=rows.index, dtype=float))


def _previous_average_volume(rows: pd.DataFrame, s: Settings) -> pd.Series:
    """The average volume of the same stock's earlier rows. The day itself is left out."""
    by_stock = rows.sort_values("date").groupby(CODE)["Volume"]
    # The result keeps the sorted order. It is matched back to `rows` by index.
    return by_stock.transform(
        lambda volume: volume.shift().rolling(s.volume_window, min_periods=s.min_volume_days).mean()
    )


def _ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    """Blank where the denominator is zero or missing."""
    return numerator / denominator.where(denominator != 0)

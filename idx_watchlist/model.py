"""Stage 3: pooled linear regression.

One regression over all stocks together. It trains only on days before the day being
forecast.
"""

from dataclasses import dataclass
from datetime import date

import pandas as pd
from sklearn.linear_model import LinearRegression

from idx_watchlist.config import Settings
from idx_watchlist.features import FEATURE_COLUMNS
from idx_watchlist.load import CODE
from idx_watchlist.pricing import net_return
from idx_watchlist.screen import rank_candidates

# Five coefficients and an intercept are estimated (planning.md, Q13). A mathematical
# minimum, not a sign of quality.
MIN_TRAINING_ROWS = 7
PREDICTION_COLUMNS = (CODE, "predicted_gross", "predicted_net", "regression_rank")
# Predictions that agree to this many decimals are equal, and the code decides.
TIE_DECIMALS = 12


@dataclass(frozen=True)
class ModelResult:
    predictions: pd.DataFrame  # PREDICTION_COLUMNS, best first
    training_rows: int
    training_days: int
    skipped_reason: str | None  # why there are no predictions
    # Past rows that passed both stages but cannot train. Each is counted once.
    missing_ratio: int = 0
    missing_target: int = 0  # all five ratios are there


def predict(rows: pd.DataFrame, day: date, s: Settings) -> ModelResult:
    """Predict the next day's open-to-close return of the stocks ranked on `day`.

    `rows` is the whole table after `filter_volatility`, with `target`. A stock with a
    blank input gets no prediction.
    """
    inputs = list(FEATURE_COLUMNS)
    past = rows[(rows["date"] < day) & rows["passed_screen"] & rows["passed_volatility"]]
    no_ratio = past[inputs].isna().any(axis=1)
    no_target = ~no_ratio & past["target"].isna()
    training = past[~no_ratio & ~no_target]
    ranked = rank_candidates(rows, day)
    today = ranked[ranked[inputs].notna().all(axis=1)]

    def result(predictions: pd.DataFrame, skipped_reason: str | None = None) -> ModelResult:
        return ModelResult(
            predictions,
            len(training),
            training["date"].nunique(),
            skipped_reason,
            missing_ratio=int(no_ratio.sum()),
            missing_target=int(no_target.sum()),
        )

    nothing = pd.DataFrame(columns=list(PREDICTION_COLUMNS))
    if len(training) < MIN_TRAINING_ROWS:
        reason = f"{len(training)} training rows, at least {MIN_TRAINING_ROWS} are needed"
        return result(nothing, reason)
    if today.empty:
        return result(nothing, "no stock to predict today")

    model = LinearRegression().fit(training[inputs], training["target"])
    gross = model.predict(today[inputs])
    predictions = (
        today[[CODE]]
        .assign(
            predicted_gross=gross,
            predicted_net=net_return(gross, s),
            tie_key=gross.round(TIE_DECIMALS),
        )
        .sort_values(["tie_key", CODE], ascending=[False, True])
        .assign(regression_rank=range(1, len(today) + 1))
        .reset_index(drop=True)
    )
    return result(predictions[list(PREDICTION_COLUMNS)])

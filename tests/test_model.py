"""Tests for idx_watchlist.model."""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from idx_watchlist.config import load_settings
from idx_watchlist.features import FEATURE_COLUMNS
from idx_watchlist.model import MIN_TRAINING_ROWS, PREDICTION_COLUMNS, ModelResult, predict

SETTINGS = load_settings(Path(__file__).parent / "fixtures" / "config.toml")
DAY_1 = date(2026, 12, 14)
DAY_2 = date(2026, 12, 15)
DAY = date(2026, 12, 16)
LATER = date(2026, 12, 17)

ZEROS = (0, 0, 0, 0, 0)

# Inputs in the order of FEATURE_COLUMNS and the target, from the made-up rule
# target = 0.01 + 0.02a - 0.01b + 0.03c + 0d + 0.04e.
TRAINING = (
    (DAY_1, ZEROS, 0.01),
    (DAY_1, (1, 0, 0, 0, 0), 0.03),
    (DAY_1, (0, 1, 0, 0, 0), 0.00),
    (DAY_1, (0, 0, 1, 0, 0), 0.04),
    (DAY_2, (0, 0, 0, 1, 0), 0.01),
    (DAY_2, (0, 0, 0, 0, 1), 0.05),
    (DAY_2, (1, 1, 1, 1, 1), 0.09),
)


def model_row(code: str, day: date, inputs, target: float = np.nan, **changes) -> dict:
    """A row as `predict` receives it, passing both stages."""
    row = {
        "date": day,
        "Kode Saham": code,
        "passed_screen": True,
        "passed_volatility": True,
        "volatility": 0.02,
        **{column: float(value) for column, value in zip(FEATURE_COLUMNS, inputs, strict=True)},
        "target": target,
    }
    row.update(changes)
    return row


def training_rows(count: int = len(TRAINING)) -> list[dict]:
    return [
        model_row(f"T{number}", day, inputs, target)
        for number, (day, inputs, target) in enumerate(TRAINING[:count])
    ]


def today_rows(**changes) -> list[dict]:
    return [
        model_row("ZZZZ", DAY, (1, 0, 0, 0, 1), **changes),
        model_row("AAAA", DAY, (0.5, 0.5, 0.5, 0.5, 0.5), **changes),
    ]


def run(rows: list[dict]) -> ModelResult:
    return predict(pd.DataFrame(rows), DAY, SETTINGS)


def assert_same_as_base(result: ModelResult) -> None:
    """The same predictions, from the same seven training rows."""
    base = run(training_rows() + today_rows())

    pd.testing.assert_frame_equal(result.predictions, base.predictions)
    assert result.training_rows == 7
    assert result.training_days == 2
    assert result.skipped_reason is None


def assert_skipped(result: ModelResult, reason: str) -> None:
    assert result.skipped_reason == reason
    assert result.predictions.empty
    assert result.predictions.columns.tolist() == list(PREDICTION_COLUMNS)


def test_names():
    assert MIN_TRAINING_ROWS == 7
    assert PREDICTION_COLUMNS == (
        "Kode Saham",
        "predicted_gross",
        "predicted_net",
        "regression_rank",
    )


def test_the_regression_recovers_the_rule():
    result = run(training_rows() + today_rows())
    table = result.predictions

    assert table.columns.tolist() == list(PREDICTION_COLUMNS)
    assert table.index.tolist() == [0, 1]
    assert table["Kode Saham"].tolist() == ["ZZZZ", "AAAA"]
    assert table["predicted_gross"].tolist() == pytest.approx([0.07, 0.05])
    # 1.07 x 0.995378 - 1 and 1.05 x 0.995378 - 1
    assert table["predicted_net"].tolist() == pytest.approx([0.065055, 0.045147], abs=5e-7)
    assert table["regression_rank"].tolist() == [1, 2]
    assert result.training_rows == 7
    assert result.training_days == 2
    assert result.skipped_reason is None


def test_six_training_rows_are_too_few():
    result = run(training_rows(6) + today_rows())

    assert_skipped(result, "6 training rows, at least 7 are needed")
    assert result.training_rows == 6
    assert result.training_days == 2


def test_no_training_rows():
    result = run(today_rows())

    assert_skipped(result, "0 training rows, at least 7 are needed")
    assert result.training_rows == 0
    assert result.training_days == 0


@pytest.mark.parametrize("flag", ["passed_screen", "passed_volatility"])
def test_a_past_row_that_failed_a_stage_is_not_used(flag):
    failed = model_row("FAIL", DAY_1, ZEROS, 10.0, **{flag: False})

    assert_same_as_base(run(training_rows() + [failed] + today_rows()))


def test_the_target_of_the_forecast_day_is_not_used():
    assert_same_as_base(run(training_rows() + today_rows(target=10.0)))


def test_a_later_row_is_neither_used_nor_predicted():
    later = model_row("LATE", LATER, ZEROS, 10.0)

    result = run(training_rows() + today_rows() + [later])

    assert_same_as_base(result)
    assert "LATE" not in result.predictions["Kode Saham"].tolist()


@pytest.mark.parametrize("column", ["ret", "volume_surge", "target"])
def test_a_past_row_with_a_blank_is_not_used(column):
    blank = model_row("BLNK", DAY_1, ZEROS, **{"target": 10.0, column: np.nan})

    assert_same_as_base(run(training_rows() + [blank] + today_rows()))


def left_out_rows() -> list[dict]:
    """Past rows that passed both stages and cannot be used: two lack a ratio, one a target."""
    return [
        model_row("NRAT", DAY_1, ZEROS, 10.0, ret=np.nan),
        model_row("BOTH", DAY_1, ZEROS, foreign_flow=np.nan),  # counted once, as a ratio
        model_row("NTAR", DAY_2, ZEROS),
    ]


def test_no_row_is_left_out_when_every_past_row_is_complete():
    result = run(training_rows() + today_rows())

    assert (result.missing_ratio, result.missing_target) == (0, 0)


def test_left_out_rows_are_counted_once_each():
    result = run(training_rows() + left_out_rows() + today_rows())

    assert_same_as_base(result)
    assert (result.missing_ratio, result.missing_target) == (2, 1)


@pytest.mark.parametrize("column", FEATURE_COLUMNS)
def test_a_blank_in_any_ratio_is_counted(column):
    blank = model_row("BLNK", DAY_1, ZEROS, 10.0, **{column: np.nan})

    result = run(training_rows() + [blank] + today_rows())

    assert (result.missing_ratio, result.missing_target) == (1, 0)


@pytest.mark.parametrize(
    ("day", "changes"),
    [
        (DAY_1, {"passed_screen": False}),
        (DAY_1, {"passed_volatility": False}),
        (DAY, {}),
        (LATER, {}),
    ],
    ids=["failed stage 1", "failed stage 2", "forecast day", "later"],
)
def test_only_past_candidates_are_counted_as_left_out(day, changes):
    rows = [
        model_row("NRAT", day, ZEROS, 10.0, ret=np.nan, **changes),
        model_row("NTAR", day, ZEROS, **changes),
    ]

    result = run(training_rows() + today_rows() + rows)

    assert (result.missing_ratio, result.missing_target) == (0, 0)


def test_left_out_rows_are_counted_when_the_regression_is_skipped():
    result = run(training_rows(6) + left_out_rows() + today_rows())

    assert_skipped(result, "6 training rows, at least 7 are needed")
    assert (result.missing_ratio, result.missing_target) == (2, 1)


def test_no_candidates_today():
    result = run(training_rows())

    assert_skipped(result, "no stock to predict today")
    assert result.training_rows == 7
    assert result.training_days == 2


@pytest.mark.parametrize("column", ["ret", "day_range"])
def test_a_stock_with_a_blank_input_today_is_not_predicted(column):
    # It can still be ranked by the screener, which does not use these two.
    blank = model_row("BLNK", DAY, ZEROS, **{column: np.nan})

    assert_same_as_base(run(training_rows() + today_rows() + [blank]))


def test_the_only_candidate_has_a_blank_input():
    blank = model_row("BLNK", DAY, ZEROS, ret=np.nan)

    result = run(training_rows() + [blank])

    assert_skipped(result, "no stock to predict today")
    assert result.training_rows == 7


def test_equal_predictions_are_ordered_by_code():
    flat = [{**row, "target": 0.01} for row in training_rows()]

    table = run(flat + today_rows()).predictions

    assert table["predicted_gross"].tolist() == pytest.approx([0.01, 0.01])
    assert table["Kode Saham"].tolist() == ["AAAA", "ZZZZ"]
    assert table["regression_rank"].tolist() == [1, 2]


def test_predictions_that_are_equal_on_paper_are_ordered_by_code():
    # Both are 0.03: AAAA from 0.01 + 0.02 and ZZZZ from 0.01 + 0.04 x 0.5. The fitted
    # floats differ in the last digits, with ZZZZ above AAAA.
    today = [
        model_row("ZZZZ", DAY, (0, 0, 0, 0, 0.5)),
        model_row("AAAA", DAY, (1, 0, 0, 0, 0)),
    ]

    table = run(training_rows() + today).predictions

    assert table["predicted_gross"].tolist() == pytest.approx([0.03, 0.03])
    assert table["Kode Saham"].tolist() == ["AAAA", "ZZZZ"]


def test_predict_does_not_change_its_input():
    rows = pd.DataFrame(training_rows() + today_rows())
    before = rows.copy()

    predict(rows, DAY, SETTINGS)

    pd.testing.assert_frame_equal(rows, before)

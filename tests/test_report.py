"""Tests for idx_watchlist.report."""

import dataclasses
from datetime import date
from fnmatch import fnmatch
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from idx_watchlist.config import load_settings
from idx_watchlist.load import LoadResult
from idx_watchlist.model import PREDICTION_COLUMNS, ModelResult
from idx_watchlist.report import (
    WATCHLIST_COLUMNS,
    build_ranked,
    build_watchlist,
    header_lines,
    next_weekday,
    table_lines,
    write_ranked,
    write_watchlist,
)
from idx_watchlist.scorecard import WATCHLIST_PATTERN

SETTINGS = load_settings(Path(__file__).parent / "fixtures" / "config.toml")
DATA_DATE = date(2026, 12, 22)


@pytest.fixture
def s(tmp_path):
    return dataclasses.replace(SETTINGS, output_dir=tmp_path / "output")


def ranked_row(code: str, rank: int, **changes) -> dict:
    row = {
        "Kode Saham": code,
        "screener_rank": rank,
        "screener_score": 1 - rank / 100,
        "Penutupan": 1045,
        "Bid": 1045,
        "Offer": 1050,
        "volatility": 0.026,
        "ret": 0.045,
        "day_range": 0.065,
        "close_position": 0.77,
        "volume_surge": 2.0,
        "foreign_flow": 0.1,
    }
    row.update(changes)
    return row


def ranked_table(*rows: dict) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=list(ranked_row("AAAA", 1)))
    return pd.DataFrame(list(rows))


def model_result(*predictions: tuple, skipped: str | None = None) -> ModelResult:
    """Each prediction is (code, gross, net, regression rank)."""
    table = pd.DataFrame(list(predictions) or None, columns=list(PREDICTION_COLUMNS))
    return ModelResult(table, 190, 3, skipped)


def watchlist(ranked, model=None, s=SETTINGS, data_date=DATA_DATE, file_count=7):
    model = model or model_result()
    return build_watchlist(ranked, model, data_date, file_count, s)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 22), date(2026, 12, 23)),  # Tuesday
        (date(2026, 12, 18), date(2026, 12, 21)),  # Friday
        (date(2026, 12, 19), date(2026, 12, 21)),  # Saturday
        (date(2026, 12, 31), date(2027, 1, 1)),  # Thursday
    ],
)
def test_next_weekday(day, expected):
    assert next_weekday(day) == expected


def test_watchlist_columns_are_fixed_and_leave_out_the_target():
    ranked = ranked_table(ranked_row("AAAA", 1, target=0.5))

    table = watchlist(ranked)

    assert WATCHLIST_COLUMNS == (
        "data_date",
        "forecast_date",
        "label",
        "Kode Saham",
        "screener_rank",
        "screener_score",
        "regression_rank",
        "predicted_gross",
        "predicted_net",
        "Penutupan",
        "volatility",
        "volume_surge",
        "foreign_flow",
        "break_even",
        "est_ara",
        "est_arb",
        "warnings",
    )
    assert tuple(table.columns) == WATCHLIST_COLUMNS


def test_dates_break_even_and_limits_for_a_close_of_1045():
    row = watchlist(ranked_table(ranked_row("AAAA", 1))).iloc[0]

    assert row["data_date"] == date(2026, 12, 22)
    assert row["forecast_date"] == date(2026, 12, 23)
    assert (row["break_even"], row["est_ara"], row["est_arb"]) == (1050, 1305, 975)
    assert row["warnings"] == ""


def test_limits_are_blank_with_a_warning_after_they_expire():
    row = watchlist(ranked_table(ranked_row("AAAA", 1)), data_date=date(2026, 12, 31)).iloc[0]

    assert pd.isna(row["est_ara"])
    assert pd.isna(row["est_arb"])
    assert "price limits expired" in row["warnings"]


def test_top_n_rows_stay_in_screener_order_even_when_the_regression_differs():
    codes = [f"S{number:03d}" for number in range(1, 13)]
    ranked = ranked_table(*(ranked_row(code, rank) for rank, code in enumerate(codes, 1)))
    # The regression likes the last screener stock best.
    model = model_result(
        *((code, 0.01, 0.005, rank) for rank, code in enumerate(reversed(codes), 1))
    )

    table = watchlist(ranked, model)
    everything = build_ranked(ranked, model, DATA_DATE, 7, SETTINGS)

    assert list(table["Kode Saham"]) == codes[:10]
    assert list(table["screener_rank"]) == list(range(1, 11))
    assert list(table["regression_rank"]) == list(range(12, 2, -1))
    assert list(everything["Kode Saham"]) == codes


@pytest.mark.parametrize(
    ("file_count", "expected"),
    [
        (119, "PIPELINE TEST; Special-status filter not applied"),
        (120, "Special-status filter not applied"),
    ],
)
def test_label_depends_on_the_history_length(file_count, expected):
    row = watchlist(ranked_table(ranked_row("AAAA", 1)), file_count=file_count).iloc[0]

    assert row["label"] == expected
    assert "PIPELINE TEST" not in row["warnings"]


@pytest.mark.parametrize(
    ("gross", "net", "below"),
    [(0.004, -0.000640, True), (0.006, 0.001351, False)],
)
def test_a_predicted_move_below_fees_is_warned(gross, net, below):
    # net = (1 + gross) x 0.997185 / 1.001815 - 1, worked out by hand.
    model = model_result(("AAAA", gross, net, 1))

    row = watchlist(ranked_table(ranked_row("AAAA", 1)), model).iloc[0]

    assert row["predicted_net"] == pytest.approx(net, abs=1e-6)
    assert ("below fees" in row["warnings"]) is below


@pytest.mark.parametrize(("column", "warning"), [("Bid", "no bid"), ("Offer", "no offer")])
def test_a_missing_bid_or_offer_is_warned(column, warning):
    row = watchlist(ranked_table(ranked_row("AAAA", 1, **{column: 0}))).iloc[0]

    assert row["warnings"] == warning


def test_several_warnings_are_joined():
    ranked = ranked_table(ranked_row("AAAA", 1, Bid=0, Offer=0))

    row = watchlist(ranked, model_result(("AAAA", 0.0, -0.004622, 1))).iloc[0]

    assert row["warnings"] == "no bid; no offer; below fees"


def test_skipped_regression_leaves_its_columns_blank_without_a_warning():
    table = watchlist(ranked_table(ranked_row("AAAA", 1)), model_result(skipped="too few rows"))

    row = table.iloc[0]
    assert pd.isna(row["regression_rank"])
    assert np.isnan(row["predicted_gross"])
    assert np.isnan(row["predicted_net"])
    assert row["warnings"] == ""
    assert table["predicted_gross"].dtype == float
    assert table["regression_rank"].dtype == "Int64"


@pytest.mark.parametrize("column", ["ret", "day_range"])
def test_a_stock_with_a_blank_input_keeps_its_place_and_is_warned(column):
    ranked = ranked_table(
        ranked_row("AAAA", 1),
        ranked_row("BBBB", 2, **{column: np.nan}),
        ranked_row("CCCC", 3),
    )
    model = model_result(("CCCC", 0.02, 0.015, 1), ("AAAA", 0.01, 0.005, 2))

    table = watchlist(ranked, model)

    assert list(table["Kode Saham"]) == ["AAAA", "BBBB", "CCCC"]
    blank = table.iloc[1]
    assert pd.isna(blank["regression_rank"])
    assert np.isnan(blank["predicted_net"])
    assert blank["warnings"] == f"no prediction, blank input: {column}"
    assert list(table["warnings"].iloc[[0, 2]]) == ["", ""]


def test_building_the_tables_does_not_change_the_inputs():
    ranked = ranked_table(ranked_row("AAAA", 1))
    model = model_result(("AAAA", 0.01, 0.005, 1))
    ranked_before, predictions_before = ranked.copy(), model.predictions.copy()

    build_watchlist(ranked, model, DATA_DATE, 7, SETTINGS)
    build_ranked(ranked, model, DATA_DATE, 7, SETTINGS)

    pd.testing.assert_frame_equal(ranked, ranked_before)
    pd.testing.assert_frame_equal(model.predictions, predictions_before)


def read_cells(path: Path) -> list[list[str]]:
    return [line.split(",") for line in path.read_text(encoding="utf-8").splitlines()]


def test_the_csv_writes_a_rank_next_to_a_blank_as_a_whole_number(s):
    ranked = ranked_table(ranked_row("AAAA", 1), ranked_row("BBBB", 2, ret=np.nan))
    table = watchlist(ranked, model_result(("AAAA", 0.01, 0.005, 3)), s)

    path = write_watchlist(table, DATA_DATE, s)

    assert path == s.output_dir / "watchlist_2026-12-22.csv"
    header, first, second = read_cells(path)[:3]
    assert header == list(WATCHLIST_COLUMNS)
    values = dict(zip(header, first))
    assert values["data_date"] == "2026-12-22"
    assert values["regression_rank"] == "3"
    assert (values["break_even"], values["est_ara"], values["est_arb"]) == ("1050", "1305", "975")
    assert second[header.index("regression_rank")] == ""


def test_writing_again_replaces_the_file(s):
    two = watchlist(ranked_table(ranked_row("AAAA", 1), ranked_row("BBBB", 2)), s=s)
    one = watchlist(ranked_table(ranked_row("CCCC", 1)), s=s)

    write_watchlist(two, DATA_DATE, s)
    path = write_watchlist(one, DATA_DATE, s)

    rows = read_cells(path)
    assert len(rows) == 2
    assert rows[1][3] == "CCCC"


def test_the_ranked_file_holds_every_ranked_stock(s):
    ranked = ranked_table(*(ranked_row(f"S{rank:03d}", rank) for rank in range(1, 13)))

    path = write_ranked(build_ranked(ranked, model_result(), DATA_DATE, 7, s), DATA_DATE, s)

    assert path == s.output_dir / "ranked_2026-12-22.csv"
    assert len(read_cells(path)) == 13


def test_no_stocks_gives_a_csv_with_only_the_header(s):
    table = watchlist(ranked_table(), s=s)

    path = write_watchlist(table, DATA_DATE, s)

    assert read_cells(path) == [list(WATCHLIST_COLUMNS)]
    assert table_lines(table) == ["No stocks on the watchlist."]


def test_table_lines_show_blanks_as_dashes_and_warnings_below():
    ranked = ranked_table(ranked_row("AAAA", 1, Bid=0), ranked_row("BBBB", 2))

    lines = table_lines(watchlist(ranked, model_result(skipped="too few rows")))

    cells = [line.split() for line in lines]
    aaaa = next(row for row in cells if row[:2] == ["1", "AAAA"])
    assert aaaa.count("-") == 3  # regression rank and both predictions
    assert {"1,045", "1,050", "1,305", "975"} <= set(aaaa)
    assert "  AAAA: no bid" in lines
    assert not any(line.startswith("  BBBB:") for line in lines)
    assert not any("nan" in line or "<NA>" in line for line in lines)


def load_result(dates, dropped=(), warnings=()) -> LoadResult:
    return LoadResult(
        rows=pd.DataFrame(),
        dates=tuple(dates),
        dropped=pd.DataFrame(list(dropped) or None, columns=["date", "Kode Saham", "reason"]),
        gaps=frozenset(),
        warnings=tuple(warnings),
        remarks=pd.DataFrame(),
    )


def stage_rows(day: date, *rows: tuple) -> pd.DataFrame:
    """Each row is (passed stage 1, passed stage 2, reason)."""
    table = pd.DataFrame(
        list(rows), columns=["passed_screen", "passed_volatility", "reject_reason"]
    )
    return table.assign(date=day)


def test_header_lines_report_everything_in_order():
    loaded = load_result(
        [date(2026, 12, 21), DATA_DATE],
        dropped=[
            (date(2026, 12, 21), "DDDD", "volume 0"),
            (DATA_DATE, "DDDD", "volume 0"),
            (DATA_DATE, "EEEE", "not traded on file date"),
        ],
        warnings=["Note: AAAA differs"],
    )
    rows = stage_rows(
        DATA_DATE,
        (True, True, ""),
        (True, True, ""),
        (True, False, "volatility below minimum"),
        (False, True, "value below minimum; frequency below minimum"),
    )
    ranked = ranked_table(ranked_row("AAAA", 1), ranked_row("BBBB", 2, ret=np.nan))
    model = dataclasses.replace(
        model_result(("AAAA", 0.01, 0.005, 1)), missing_ratio=12, missing_target=3
    )

    lines = [" ".join(line.split()) for line in header_lines(loaded, rows, ranked, model, SETTINGS)]

    expected = [
        "Data date: 2026-12-22",
        "Forecast date: 2026-12-23",
        "Label: PIPELINE TEST; Special-status filter not applied",
        "Note: AAAA differs",
        "volume 0 2",
        "not traded on file date 1",
        "Traded on the data date 4",
        "Passed stage 1 (screener) 3",
        "Passed stage 2 (volatility) 2",
        "Ranked 2",
        "On the watchlist 2",
        "value below minimum 1",
        "frequency below minimum 1",
        "volatility below minimum 1",
        "Regression training: 190 rows over 3 days",
        "Left out of training, missing a ratio: 12",
        "Left out of training, no next-day target: 3",
        "Ranked stocks with no prediction: 1",
    ]
    found = [line for line in lines if line in expected]
    assert sorted(found) == sorted(expected)
    training = lines.index("Regression training: 190 rows over 3 days")
    assert lines[training + 1 : training + 3] == [
        "Left out of training, missing a ratio: 12",
        "Left out of training, no next-day target: 3",
    ]
    in_order = ["Data date:", "Forecast date:", "Label:", "ARB", "Holidays", "Remarks"]
    in_order += ["Load warnings", "Dropped at load", "Rows on", "Rejected", "Regression"]
    positions = [next(i for i, line in enumerate(lines) if text in line) for text in in_order]
    assert positions == sorted(positions)
    assert not any("expired" in line for line in lines)


def test_header_lines_give_the_reason_the_regression_was_skipped():
    rows = stage_rows(DATA_DATE, (True, True, ""))
    model = model_result(skipped="6 training rows, at least 7 are needed")

    lines = header_lines(
        load_result([DATA_DATE]), rows, ranked_table(ranked_row("AAAA", 1)), model, SETTINGS
    )

    assert "Regression skipped: 6 training rows, at least 7 are needed" in lines
    assert "Ranked stocks with no prediction: 1" in lines
    # Zero counts are shown too.
    assert "Left out of training, missing a ratio: 0" in lines
    assert "Left out of training, no next-day target: 0" in lines


def test_header_lines_warn_when_the_limits_have_expired():
    day = date(2026, 12, 31)

    lines = header_lines(
        load_result([day]), stage_rows(day), ranked_table(), model_result(), SETTINGS
    )

    assert any("expired on 2026-12-31" in line for line in lines)
    assert "Forecast date: 2027-01-01" in lines
    assert "  none" in lines


@pytest.mark.parametrize(
    "failure",
    [OSError(28, "No space left on device", "elsewhere"), ValueError("stopped half way")],
    ids=["disk full", "other error"],
)
def test_a_failed_write_keeps_the_old_file_and_leaves_no_temp_file(s, monkeypatch, failure):
    table = watchlist(ranked_table(ranked_row("AAAA", 1)), s=s)
    path = write_watchlist(table, DATA_DATE, s)
    before = path.read_bytes()
    written_to = []

    def half_written(self, target, **options):
        written_to.append(Path(target))
        Path(target).write_text("data_date,forecast", encoding="utf-8")
        raise failure

    monkeypatch.setattr(pd.DataFrame, "to_csv", half_written)

    with pytest.raises(type(failure)) as raised:
        write_watchlist(table, DATA_DATE, s)

    assert path.read_bytes() == before
    assert list(s.output_dir.iterdir()) == [path]
    assert written_to[0].parent == s.output_dir
    assert not fnmatch(written_to[0].name, WATCHLIST_PATTERN)  # score must never read it
    if isinstance(failure, OSError):
        assert raised.value.filename == str(path)


def test_a_write_onto_a_folder_names_the_target_and_leaves_no_temp_file(s):
    target = s.output_dir / "watchlist_2026-12-22.csv"
    target.mkdir(parents=True)  # replacing it fails, as replacing a locked file does
    table = watchlist(ranked_table(ranked_row("AAAA", 1)), s=s)

    with pytest.raises(OSError) as raised:
        write_watchlist(table, DATA_DATE, s)

    assert raised.value.filename == str(target)
    assert list(s.output_dir.iterdir()) == [target]


def test_a_smaller_top_n_limits_the_watchlist_and_the_header_count():
    settings = dataclasses.replace(SETTINGS, top_n=2)
    ranked = ranked_table(ranked_row("AAAA", 1), ranked_row("BBBB", 2), ranked_row("CCCC", 3))
    rows = stage_rows(DATA_DATE, *[(True, True, "")] * 3)

    table = build_watchlist(ranked, model_result(), DATA_DATE, 7, settings)
    header = header_lines(load_result([DATA_DATE]), rows, ranked, model_result(), settings)

    assert list(table["Kode Saham"]) == ["AAAA", "BBBB"]
    lines = [" ".join(line.split()) for line in header]
    assert "Ranked 3" in lines
    assert "On the watchlist 2" in lines

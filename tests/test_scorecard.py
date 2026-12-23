"""Tests for idx_watchlist.scorecard."""

import dataclasses
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from idx_watchlist.config import load_settings
from idx_watchlist.load import DataError, load_folder
from idx_watchlist.report import WATCHLIST_COLUMNS
from idx_watchlist.scorecard import (
    SCORECARD_COLUMNS,
    append_scorecard,
    read_scorecard,
    read_watchlists,
    score_picks,
)
from tests.fixtures.builders import make_row, write_day

SETTINGS = load_settings(Path(__file__).parent / "fixtures" / "config.toml")
DAY_1, DAY_2, DAY_3 = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)


@pytest.fixture
def raw_dir(tmp_path) -> Path:
    return tmp_path / "raw"


@pytest.fixture
def output_dir(tmp_path) -> Path:
    folder = tmp_path / "output"
    folder.mkdir()
    return folder


def second_day(code: str, **changes) -> dict:
    """A row that follows the default row: opens at 1,050 and closes at 1,065."""
    row = {
        "Sebelumnya": 1045,
        "Open Price": 1050,
        "First Trade": 1050,
        "Tertinggi": 1070,
        "Terendah": 1040,
        "Penutupan": 1065,
        "Selisih": 20,
        "Nilai": 31_500_000_000,
    }
    row.update(changes)
    return make_row(code, **row)


def loaded(raw_dir: Path, *second: dict, codes=("AAAA",)):
    """Day 1 with the default row for each code, then day 2 with the given rows."""
    write_day(raw_dir, "14 Des 2026", [make_row(code) for code in codes])
    if second:
        write_day(raw_dir, "15 Des 2026", list(second))
    return load_folder(raw_dir)


def pick_row(code: str, data_date: date = DAY_1, **changes) -> dict:
    row = {
        "data_date": data_date,
        "forecast_date": date(2026, 12, 15),
        "label": "PIPELINE TEST; Special-status filter not applied",
        "Kode Saham": code,
        "screener_rank": 1,
        "screener_score": 0.75,
        "regression_rank": 2,
        "predicted_gross": 0.006,
        "predicted_net": 0.001351,
        "Penutupan": 1045,
        "volatility": 0.026,
        "volume_surge": 2.0,
        "foreign_flow": 0.1,
        "break_even": 1050,
        "est_ara": 1305,
        "est_arb": 975,
        "warnings": "",
    }
    row.update(changes)
    return row


def picks(*rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=list(WATCHLIST_COLUMNS))


def nothing_recorded() -> pd.DataFrame:
    return pd.DataFrame(columns=list(SCORECARD_COLUMNS))


def score(picked, result, recorded=None):
    return score_picks(
        picked, result, nothing_recorded() if recorded is None else recorded, SETTINGS
    )


def test_a_pick_that_traded_is_scored_at_the_next_open_and_close(raw_dir):
    rows, warnings = score(picks(pick_row("AAAA")), loaded(raw_dir, second_day("AAAA")))

    assert warnings == []
    assert tuple(rows.columns) == SCORECARD_COLUMNS
    assert SCORECARD_COLUMNS == (
        "data_date",
        "result_date",
        "Kode Saham",
        "label",
        "screener_rank",
        "regression_rank",
        "predicted_net",
        "entry_open",
        "Penutupan",
        "gross_return",
        "net_return",
        "status",
    )
    row = rows.iloc[0]
    assert (row["data_date"], row["result_date"], row["Kode Saham"]) == (DAY_1, DAY_2, "AAAA")
    assert row["label"] == "PIPELINE TEST; Special-status filter not applied"
    assert (row["screener_rank"], row["regression_rank"]) == (1, 2)
    assert row["predicted_net"] == pytest.approx(0.001351)
    assert row["entry_open"] == 1050
    assert row["Penutupan"] == 1065  # the result day's close, not the pick's 1,045
    assert row["gross_return"] == pytest.approx(0.014286, abs=1e-6)  # 15 / 1,050
    assert row["net_return"] == pytest.approx(0.009598, abs=1e-6)  # 1,062.002 / 1,051.906 - 1
    assert row["status"] == "scored"


@pytest.mark.parametrize(
    "second",
    [
        [second_day("AAAA", Volume=0, Nilai=0), second_day("BBBB")],
        [second_day("BBBB")],
    ],
    ids=["volume 0", "code missing"],
)
def test_a_pick_without_a_row_on_the_next_day_did_not_trade(raw_dir, second):
    rows, warnings = score(picks(pick_row("AAAA")), loaded(raw_dir, *second))

    assert warnings == []
    row = rows.iloc[0]
    assert row["status"] == "not traded"
    for column in ("entry_open", "Penutupan", "gross_return", "net_return"):
        assert np.isnan(row[column]), column


def test_a_pick_without_an_open_price_has_no_return(raw_dir):
    result = loaded(raw_dir, second_day("AAAA", **{"Open Price": 0, "First Trade": 0}))

    rows, warnings = score(picks(pick_row("AAAA")), result)

    assert warnings == []
    row = rows.iloc[0]
    assert row["status"] == "no open price"
    assert row["Penutupan"] == 1065
    for column in ("entry_open", "gross_return", "net_return"):
        assert np.isnan(row[column]), column


def test_a_suspected_missing_day_leaves_the_picks_unscored_with_one_warning(raw_dir):
    result = loaded(
        raw_dir,
        second_day("AAAA", Sebelumnya=900, Selisih=165),
        second_day("BBBB", Sebelumnya=900, Selisih=165),
        codes=("AAAA", "BBBB"),
    )
    assert result.gaps == {DAY_2}

    rows, warnings = score(picks(pick_row("AAAA"), pick_row("BBBB")), result)

    assert rows.empty
    assert tuple(rows.columns) == SCORECARD_COLUMNS
    assert len(warnings) == 1
    assert "2026-12-14" in warnings[0]
    assert "missing" in warnings[0]


def test_picks_from_a_date_that_is_not_loaded_give_one_warning(raw_dir):
    early = date(2026, 12, 11)

    rows, warnings = score(
        picks(pick_row("AAAA", early), pick_row("BBBB", early)),
        loaded(raw_dir, second_day("AAAA")),
    )

    assert rows.empty
    assert len(warnings) == 1
    assert "2026-12-11" in warnings[0]
    assert "not in the loaded files" in warnings[0]


def test_picks_of_the_latest_date_are_waiting(raw_dir):
    rows, warnings = score(
        picks(pick_row("AAAA"), pick_row("BBBB")), loaded(raw_dir, codes=("AAAA", "BBBB"))
    )

    assert rows.empty
    assert len(warnings) == 1
    assert warnings[0].startswith("Waiting")
    assert "2026-12-14" in warnings[0]


def test_each_pick_is_scored_against_the_day_after_its_own_data_date(raw_dir):
    write_day(raw_dir, "14 Des 2026", [make_row("AAAA")])
    write_day(raw_dir, "15 Des 2026", [second_day("AAAA")])
    write_day(
        raw_dir,
        "16 Des 2026",
        [second_day("AAAA", Sebelumnya=1065, Penutupan=1070, Selisih=5)],
    )

    rows, warnings = score(picks(pick_row("AAAA", DAY_2), pick_row("AAAA")), load_folder(raw_dir))

    assert warnings == []
    assert list(zip(rows["data_date"], rows["result_date"], rows["Penutupan"])) == [
        (DAY_1, DAY_2, 1065),
        (DAY_2, DAY_3, 1070),
    ]


def test_a_pick_dropped_for_negative_volume_is_not_recorded(raw_dir):
    result = loaded(raw_dir, second_day("AAAA", Volume=-1), second_day("BBBB"))

    rows, warnings = score(picks(pick_row("AAAA")), result)

    assert rows.empty
    assert len(warnings) == 1
    assert "AAAA" in warnings[0]
    assert "negative volume" in warnings[0]


def test_the_same_pick_listed_twice_gives_one_row(raw_dir):
    rows, _ = score(picks(pick_row("AAAA"), pick_row("AAAA")), loaded(raw_dir, second_day("AAAA")))

    assert len(rows) == 1


def test_a_second_score_adds_no_rows(raw_dir, output_dir):
    result = loaded(raw_dir, second_day("AAAA"))
    picked = picks(pick_row("AAAA"))
    first, _ = score(picked, result, read_scorecard(output_dir))
    append_scorecard(first, output_dir)

    second, warnings = score(picked, result, read_scorecard(output_dir))

    assert len(first) == 1
    assert second.empty
    assert warnings == []


def test_a_recorded_pick_gives_no_warning(raw_dir, output_dir):
    result = loaded(raw_dir, second_day("AAAA"))
    rows, _ = score(picks(pick_row("AAAA")), result)
    append_scorecard(rows, output_dir)
    (raw_dir / "15 Des 2026.xlsx").unlink()

    again, warnings = score(
        picks(pick_row("AAAA")), load_folder(raw_dir), read_scorecard(output_dir)
    )

    assert again.empty
    assert warnings == []


def test_scoring_no_picks_gives_nothing(raw_dir):
    rows, warnings = score(picks(), loaded(raw_dir, second_day("AAAA")))

    assert rows.empty
    assert warnings == []


def write_csv(path: Path, *rows: dict, columns=WATCHLIST_COLUMNS, **options) -> Path:
    pd.DataFrame(list(rows), columns=list(columns)).to_csv(path, index=False, **options)
    return path


def test_read_watchlists_of_an_empty_or_missing_folder(output_dir):
    for folder in (output_dir, output_dir / "missing"):
        table = read_watchlists(folder)

        assert table.empty
        assert tuple(table.columns) == WATCHLIST_COLUMNS


def test_header_only_and_empty_files_mean_no_picks(output_dir):
    write_csv(output_dir / "watchlist_2026-12-14.csv")
    (output_dir / "watchlist_2026-12-15.csv").write_bytes(b"")

    table = read_watchlists(output_dir)

    assert table.empty
    assert tuple(table.columns) == WATCHLIST_COLUMNS


def test_read_watchlists_returns_dates_and_keeps_codes_that_look_like_missing(output_dir):
    write_csv(
        output_dir / "watchlist_2026-12-14.csv",
        pick_row("NA"),
        pick_row("NULL", regression_rank=None, predicted_net=None, est_ara=None),
    )
    write_csv(output_dir / "watchlist_2026-12-15.csv", encoding="utf-8")
    write_csv(
        output_dir / "watchlist_2026-12-16.csv", pick_row("0012", DAY_3), encoding="utf-8-sig"
    )

    table = read_watchlists(output_dir)

    assert list(table["Kode Saham"]) == ["NA", "NULL", "0012"]
    assert list(table["data_date"]) == [DAY_1, DAY_1, DAY_3]
    assert list(table["warnings"]) == ["", "", ""]
    assert table["screener_rank"].dtype == "Int64"
    assert pd.isna(table["regression_rank"].iloc[1])
    assert np.isnan(table["predicted_net"].iloc[1])
    assert table["predicted_net"].iloc[0] == pytest.approx(0.001351)


def test_copies_and_ranked_files_are_not_read(output_dir):
    write_csv(output_dir / "watchlist_2026-12-14.csv", pick_row("AAAA"))
    write_csv(output_dir / "watchlist_2026-12-14 - Copy.csv", pick_row("BBBB"))
    write_csv(output_dir / "ranked_2026-12-14.csv", pick_row("CCCC"))

    assert list(read_watchlists(output_dir)["Kode Saham"]) == ["AAAA"]


@pytest.mark.parametrize(
    "rows",
    [
        [pick_row("AAAA", data_date="14/12/2026")],
        [pick_row("AAAA", predicted_net="0,0013")],
        [pick_row("AAAA", screener_rank="first")],
        [pick_row("AAAA", screener_rank=1.5)],
        [pick_row("AAAA", screener_rank=None)],
        [pick_row("")],
        [pick_row("AAAA", label="")],
        [pick_row("AAAA", screener_score=None)],
        [pick_row("AAAA", Penutupan=None)],
        [pick_row("AAAA", break_even=None)],
    ],
    ids=[
        "date format",
        "decimal comma",
        "text rank",
        "part rank",
        "blank rank",
        "blank code",
        "blank label",
        "blank score",
        "blank close",
        "blank break-even",
    ],
)
def test_a_watchlist_with_unreadable_values_names_the_file(output_dir, rows):
    write_csv(output_dir / "watchlist_2026-12-14.csv", *rows)

    with pytest.raises(DataError, match="watchlist_2026-12-14.csv"):
        read_watchlists(output_dir)


def test_a_semicolon_separated_watchlist_names_the_file(output_dir):
    write_csv(output_dir / "watchlist_2026-12-14.csv", pick_row("AAAA"), sep=";")

    with pytest.raises(DataError, match="watchlist_2026-12-14.csv.*missing column"):
        read_watchlists(output_dir)


def test_a_watchlist_with_a_missing_column_names_both(output_dir):
    columns = [column for column in WATCHLIST_COLUMNS if column != "label"]
    write_csv(output_dir / "watchlist_2026-12-14.csv", pick_row("AAAA"), columns=columns)

    with pytest.raises(DataError, match="watchlist_2026-12-14.csv.*label"):
        read_watchlists(output_dir)


def test_a_cut_off_line_names_the_file(output_dir):
    path = write_csv(output_dir / "watchlist_2026-12-14.csv", pick_row("AAAA"))
    with path.open("a", encoding="utf-8") as file:
        file.write("2026-12-14,2026-12-15\n")

    with pytest.raises(DataError, match="watchlist_2026-12-14.csv"):
        read_watchlists(output_dir)


@pytest.mark.parametrize(
    "last",
    [",AAAA,12", ",AAAA,1", ",0.001"],
    ids=["after screener_rank", "inside screener_rank", "inside predicted_net"],
)
def test_a_watchlist_cut_off_part_way_through_a_line_is_refused(output_dir, last):
    path = write_csv(output_dir / "watchlist_2026-12-14.csv", pick_row("AAAA", screener_rank=12))
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index(last) + len(last)], encoding="utf-8")

    with pytest.raises(DataError, match="watchlist_2026-12-14.csv.*blank value"):
        read_watchlists(output_dir)


@pytest.mark.parametrize("status", ["scored", "not traded", "no open price"])
def test_the_three_statuses_are_read_back(raw_dir, output_dir, status):
    rows, _ = score(picks(pick_row("AAAA")), loaded(raw_dir, second_day("AAAA")))
    append_scorecard(rows.assign(status=status), output_dir)

    assert list(read_scorecard(output_dir)["status"]) == [status]


@pytest.mark.parametrize("status", ["score", "sold"])
def test_a_scorecard_with_an_unknown_status_is_refused(raw_dir, output_dir, status):
    rows, _ = score(picks(pick_row("AAAA")), loaded(raw_dir, second_day("AAAA")))
    append_scorecard(rows.assign(status=status), output_dir)

    with pytest.raises(DataError, match="scorecard.csv.*status"):
        read_scorecard(output_dir)


@pytest.mark.parametrize(
    "content",
    [b"\n", b"\r\n\r\n", b"\xef\xbb\xbf", b"\xef\xbb\xbf\r\n", b"  "],
    ids=["newline", "blank lines", "byte order mark", "mark and newline", "spaces"],
)
def test_a_scorecard_without_content_is_empty_and_gets_a_header(raw_dir, output_dir, content):
    (output_dir / "scorecard.csv").write_bytes(content)
    rows, _ = score(picks(pick_row("AAAA")), loaded(raw_dir, second_day("AAAA")))
    assert read_scorecard(output_dir).empty

    path = append_scorecard(rows, output_dir)

    assert path.read_text(encoding="utf-8-sig").splitlines()[0] == ",".join(SCORECARD_COLUMNS)
    assert list(read_scorecard(output_dir)["Kode Saham"]) == ["AAAA"]


def test_read_scorecard_without_a_file_or_with_an_empty_one(output_dir):
    for _ in range(2):
        table = read_scorecard(output_dir)

        assert table.empty
        assert tuple(table.columns) == SCORECARD_COLUMNS
        (output_dir / "scorecard.csv").write_bytes(b"")


def test_a_scorecard_with_reordered_columns_is_refused(output_dir):
    # Rows are appended by position, so they would land under the wrong headings.
    columns = list(reversed(SCORECARD_COLUMNS))
    write_csv(output_dir / "scorecard.csv", columns=columns)

    with pytest.raises(DataError, match="scorecard.csv"):
        read_scorecard(output_dir)


def test_a_scorecard_with_an_unreadable_date_is_refused(raw_dir, output_dir):
    rows, _ = score(picks(pick_row("AAAA")), loaded(raw_dir, second_day("AAAA")))
    path = append_scorecard(rows, output_dir)
    path.write_text(path.read_text(encoding="utf-8").replace("2026-12-14", "14/12/2026"))

    with pytest.raises(DataError, match="scorecard.csv"):
        read_scorecard(output_dir)


def test_append_writes_one_header_and_no_blank_lines(raw_dir, output_dir):
    result = loaded(raw_dir, second_day("NA"), codes=("NA",))
    first, _ = score(picks(pick_row("NA")), result)
    second, _ = score(picks(pick_row("BBBB", regression_rank=pd.NA)), result)

    path = append_scorecard(first, output_dir)
    before = path.read_bytes()
    append_scorecard(second, output_dir)

    assert path == output_dir / "scorecard.csv"
    assert path.read_bytes().startswith(before)  # old rows are not rewritten
    lines = path.read_text(encoding="utf-8").split("\n")
    assert lines[0] == ",".join(SCORECARD_COLUMNS)
    assert len(lines) == 4 and lines[-1] == ""
    values = dict(zip(SCORECARD_COLUMNS, lines[1].split(",")))
    assert (values["screener_rank"], values["regression_rank"]) == ("1", "2")
    table = read_scorecard(output_dir)
    assert list(table["Kode Saham"]) == ["NA", "BBBB"]
    assert list(table["status"]) == ["scored", "not traded"]
    assert list(table["data_date"]) == [DAY_1, DAY_1]
    assert list(table["result_date"]) == [DAY_2, DAY_2]


def test_append_starts_a_new_line_after_one_left_unfinished(raw_dir, output_dir):
    result = loaded(raw_dir, second_day("AAAA"))
    first, _ = score(picks(pick_row("AAAA")), result)
    second, _ = score(picks(pick_row("BBBB")), result)
    path = append_scorecard(first, output_dir)
    path.write_bytes(path.read_bytes().rstrip(b"\r\n"))  # as after an edit by hand

    append_scorecard(second, output_dir)

    assert list(read_scorecard(output_dir)["Kode Saham"]) == ["AAAA", "BBBB"]


def test_append_creates_the_folder(tmp_path, raw_dir):
    rows, _ = score(picks(pick_row("AAAA")), loaded(raw_dir, second_day("AAAA")))
    settings = dataclasses.replace(SETTINGS, output_dir=tmp_path / "new")

    path = append_scorecard(rows, settings.output_dir)

    assert path.is_file()

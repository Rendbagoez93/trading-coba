"""Tests for idx_watchlist.load."""

import math
from datetime import date

import pandas as pd
import pytest

from idx_watchlist.load import REQUIRED_COLUMNS, DataError, load_folder, parse_idx_date, read_day
from tests.fixtures.builders import make_row, write_day

DAY_1 = "14 Des 2026"
DAY_2 = "15 Des 2026"
CODES = [f"C{number:03d}" for number in range(40)]


def remarks(third: str) -> str:
    return "--" + third + "-" * 27


def two_days(folder, mismatched: int, **changes):
    """40 codes on two days. The first `mismatched` codes break the chain on day 2."""
    write_day(folder, DAY_1, [make_row(code) for code in CODES])
    follows = {"Sebelumnya": 1045, "Selisih": 0}
    write_day(
        folder,
        DAY_2,
        [
            make_row(code, **changes) if index < mismatched else make_row(code, **follows)
            for index, code in enumerate(CODES)
        ],
    )
    return load_folder(folder)


# Dates


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("14 Des 2026", date(2026, 12, 14)),
        ("4 Jan 2027", date(2027, 1, 4)),
        ("3 Mei 2027", date(2027, 5, 3)),
    ],
)
def test_parse_idx_date(text, expected):
    assert parse_idx_date(text) == expected


def test_every_month_name_is_accepted():
    names = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]

    assert [parse_idx_date(f"1 {name} 2027").month for name in names] == list(range(1, 13))


@pytest.mark.parametrize("text", ["14 Xyz 2026", "14 Dec 2026", "31 Feb 2027", "2026-12-14"])
def test_an_unreadable_date_is_a_data_error(text):
    with pytest.raises(DataError, match=text):
        parse_idx_date(text)


# Problems that stop the run


def test_there_are_17_required_columns():
    assert len(set(REQUIRED_COLUMNS)) == 17
    assert set(make_row("AAAA")) | {"Tanggal Perdagangan Terakhir"} == set(REQUIRED_COLUMNS)


def test_a_missing_column_names_the_column_and_file(tmp_path):
    row = make_row("AAAA")
    del row["Frekuensi"]
    write_day(tmp_path, DAY_1, [row])

    with pytest.raises(DataError) as error:
        load_folder(tmp_path)

    assert "Frekuensi" in str(error.value)
    assert f"{DAY_1}.xlsx" in str(error.value)


def test_the_same_code_twice_in_a_file_names_the_code(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA"), make_row("BBBB"), make_row("BBBB")])

    with pytest.raises(DataError, match="BBBB"):
        load_folder(tmp_path)


def test_codes_that_differ_only_by_spaces_are_the_same_code(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA"), make_row("AAAA ")])

    with pytest.raises(DataError, match="listed more than once: AAAA"):
        load_folder(tmp_path)


def test_two_files_with_the_same_date_name_both_files(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA")]).rename(tmp_path / "first copy.xlsx")
    write_day(tmp_path, DAY_1, [make_row("AAAA")])

    with pytest.raises(DataError) as error:
        load_folder(tmp_path)

    assert "first copy.xlsx" in str(error.value)
    assert f"{DAY_1}.xlsx" in str(error.value)


def test_a_blank_volume_names_the_file_and_column(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA"), make_row("BBBB", Volume=None)])

    with pytest.raises(DataError) as error:
        load_folder(tmp_path)

    message = str(error.value)
    assert f"{DAY_1}.xlsx" in message
    assert "Volume" in message
    assert "BBBB" in message


@pytest.mark.parametrize("value", ["abc", "31,050,000", "inf"])
def test_a_non_numeric_value_names_the_column_and_value(tmp_path, value):
    write_day(tmp_path, DAY_1, [make_row("AAAA", Nilai=value)])

    with pytest.raises(DataError) as error:
        load_folder(tmp_path)

    assert "Nilai" in str(error.value)
    assert value in str(error.value)


@pytest.mark.parametrize("column", ["Kode Saham", "Remarks"])
def test_a_blank_text_value_stops(tmp_path, column):
    write_day(tmp_path, DAY_1, [make_row("AAAA", **{column: None})])

    with pytest.raises(DataError, match=column):
        load_folder(tmp_path)


def test_an_unreadable_date_in_a_file_names_the_file_column_and_value(tmp_path):
    row = make_row("BBBB", **{"Tanggal Perdagangan Terakhir": "14 Xyz 2026"})
    write_day(tmp_path, DAY_1, [make_row("AAAA"), row])

    with pytest.raises(DataError) as error:
        load_folder(tmp_path)

    message = str(error.value)
    assert f"{DAY_1}.xlsx" in message
    assert "Tanggal Perdagangan Terakhir" in message
    assert "14 Xyz 2026" in message


def test_a_file_with_a_header_and_no_rows_names_the_file(tmp_path):
    header = pd.DataFrame(columns=list(REQUIRED_COLUMNS))
    header.to_excel(tmp_path / f"{DAY_1}.xlsx", index=False)

    with pytest.raises(DataError, match=f"{DAY_1}.xlsx: no rows"):
        load_folder(tmp_path)


def test_a_corrupt_file_names_the_file(tmp_path):
    (tmp_path / "broken.xlsx").write_bytes(b"this is not a workbook")

    with pytest.raises(DataError, match="broken.xlsx"):
        load_folder(tmp_path)


def test_a_file_that_cannot_be_opened_names_the_file(tmp_path):
    (tmp_path / "locked.xlsx").mkdir()

    with pytest.raises(DataError, match="locked.xlsx"):
        load_folder(tmp_path)


def test_an_empty_folder_names_the_folder(tmp_path):
    folder = tmp_path / "nothing_here"
    folder.mkdir()

    with pytest.raises(DataError, match="nothing_here"):
        load_folder(folder)


# Loading


def test_read_day_returns_the_latest_date_and_every_row(tmp_path):
    older = make_row("BBBB", **{"Tanggal Perdagangan Terakhir": "11 Des 2026"})
    path = write_day(tmp_path, DAY_1, [older, make_row("AAAA")])

    day, frame = read_day(path)

    assert day == date(2026, 12, 14)
    assert list(frame["Kode Saham"]) == ["BBBB", "AAAA"]


def test_rows_are_sorted_by_date_then_code(tmp_path):
    # "4 Jan 2027" sorts before "14 Des 2026" as a file name but is the later date.
    write_day(tmp_path, "4 Jan 2027", [make_row("BBBB"), make_row("AAAA")])
    write_day(tmp_path, DAY_1, [make_row("BBBB"), make_row("AAAA")])

    result = load_folder(tmp_path)

    assert result.dates == (date(2026, 12, 14), date(2027, 1, 4))
    assert list(zip(result.rows["date"], result.rows["Kode Saham"], strict=True)) == [
        (date(2026, 12, 14), "AAAA"),
        (date(2026, 12, 14), "BBBB"),
        (date(2027, 1, 4), "AAAA"),
        (date(2027, 1, 4), "BBBB"),
    ]
    assert set(REQUIRED_COLUMNS) <= set(result.rows.columns)


def test_spaces_around_a_code_are_removed(tmp_path):
    write_day(tmp_path, DAY_1, [make_row(" AAAA ")])
    write_day(tmp_path, DAY_2, [make_row("AAAA", Sebelumnya=1045, Selisih=0)])

    assert list(load_folder(tmp_path).rows["Kode Saham"]) == ["AAAA", "AAAA"]


def test_excel_lock_files_are_skipped(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA")])
    (tmp_path / f"~${DAY_1}.xlsx").write_bytes(b"lock")

    assert load_folder(tmp_path).dates == (date(2026, 12, 14),)


@pytest.mark.parametrize("code", ["NULL", "NONE", "NA"])
def test_a_code_that_looks_like_a_missing_value_stays_text(tmp_path, code):
    write_day(tmp_path, DAY_1, [make_row(code)])

    assert list(load_folder(tmp_path).rows["Kode Saham"]) == [code]


# Warnings and drops


def test_a_wrong_selisih_is_kept_with_a_warning(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA", Selisih=40)])

    result = load_folder(tmp_path)

    assert len(result.rows) == 1
    (warning,) = result.warnings
    assert "AAAA" in warning
    assert "2026-12-14" in warning
    assert "40" in warning
    assert "45" in warning


@pytest.mark.parametrize(
    "nilai",
    [
        31_050_000_000,  # 1,035
        29_850_000_000,  # 995, the low
        31_800_000_000,  # 1,060, the high
    ],
)
def test_a_value_per_share_inside_the_range_has_no_warning(tmp_path, nilai):
    write_day(tmp_path, DAY_1, [make_row("AAAA", Nilai=nilai)])

    assert load_folder(tmp_path).warnings == ()


def test_a_value_per_share_outside_the_range_warns(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA", Nilai=31_050_000)])  # 1.035

    result = load_folder(tmp_path)

    assert len(result.rows) == 1
    (warning,) = result.warnings
    assert "AAAA" in warning
    assert "2026-12-14" in warning
    assert "1.035" in warning


def test_volume_0_is_dropped_with_a_reason(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA"), make_row("BBBB", Volume=0, Nilai=0)])

    result = load_folder(tmp_path)

    assert list(result.rows["Kode Saham"]) == ["AAAA"]
    assert result.dropped.to_dict("records") == [
        {"date": date(2026, 12, 14), "Kode Saham": "BBBB", "reason": "volume 0"}
    ]
    assert result.warnings == ()


def test_a_negative_volume_is_dropped_with_its_own_reason(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA"), make_row("BBBB", Volume=-100, Nilai=0)])

    result = load_folder(tmp_path)

    assert list(result.rows["Kode Saham"]) == ["AAAA"]
    assert result.dropped.to_dict("records") == [
        {"date": date(2026, 12, 14), "Kode Saham": "BBBB", "reason": "negative volume"}
    ]


def test_the_selisih_check_includes_rows_that_are_then_dropped(tmp_path):
    dropped = make_row("BBBB", Volume=0, Nilai=0, Selisih=40)
    write_day(tmp_path, DAY_1, [make_row("AAAA"), dropped])

    (warning,) = load_folder(tmp_path).warnings

    assert "BBBB" in warning
    assert "Selisih" in warning


def test_the_value_per_share_check_skips_rows_that_are_dropped(tmp_path):
    dropped = make_row("BBBB", Volume=0, Nilai=31_050_000)
    write_day(tmp_path, DAY_1, [make_row("AAAA"), dropped])

    assert load_folder(tmp_path).warnings == ()


@pytest.mark.parametrize("volume", [30_000_000, 0])
def test_an_older_trading_date_is_dropped_as_not_traded(tmp_path, volume):
    old = make_row("BBBB", Volume=volume, **{"Tanggal Perdagangan Terakhir": "11 Des 2026"})
    write_day(tmp_path, DAY_1, [make_row("AAAA"), old])

    result = load_folder(tmp_path)

    assert list(result.rows["Kode Saham"]) == ["AAAA"]
    assert result.dropped.to_dict("records") == [
        {"date": date(2026, 12, 14), "Kode Saham": "BBBB", "reason": "not traded on file date"}
    ]


def test_nothing_dropped_still_gives_the_dropped_columns(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA")])

    result = load_folder(tmp_path)

    assert list(result.dropped.columns) == ["date", "Kode Saham", "reason"]
    assert result.dropped.empty


@pytest.mark.parametrize(
    ("open_price", "first_trade", "expected"),
    [(0, 1010, 1010), (1005, 1010, 1005)],
)
def test_entry_open_is_the_open_price_else_the_first_trade(
    tmp_path, open_price, first_trade, expected
):
    row = make_row("AAAA", **{"Open Price": open_price, "First Trade": first_trade})
    write_day(tmp_path, DAY_1, [row])

    assert load_folder(tmp_path).rows["entry_open"].iloc[0] == expected


def test_entry_open_is_blank_without_both_prices_and_the_row_is_kept(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA", **{"Open Price": 0, "First Trade": 0})])

    result = load_folder(tmp_path)

    assert len(result.rows) == 1
    assert math.isnan(result.rows["entry_open"].iloc[0])


# Missing days


def test_one_mismatch_in_40_is_a_note_and_not_a_gap(tmp_path):
    result = two_days(tmp_path, mismatched=1)

    assert result.gaps == frozenset()
    (warning,) = result.warnings
    assert warning.startswith("Note:")
    assert "C000" in warning
    assert "2026-12-15" in warning


def test_mismatches_at_exactly_5_percent_are_notes(tmp_path):
    result = two_days(tmp_path, mismatched=2)

    assert result.gaps == frozenset()
    assert [warning.startswith("Note:") for warning in result.warnings] == [True, True]


def test_three_mismatches_in_40_are_a_suspected_missing_day(tmp_path):
    result = two_days(tmp_path, mismatched=3)

    assert result.gaps == frozenset({date(2026, 12, 15)})
    (warning,) = result.warnings
    assert not warning.startswith("Note:")
    assert "missing day" in warning
    assert "2026-12-15" in warning
    assert "3 of 40" in warning


def test_the_gap_check_includes_rows_that_are_then_dropped(tmp_path):
    result = two_days(tmp_path, mismatched=3, Volume=0, Nilai=0)

    assert result.gaps == frozenset({date(2026, 12, 15)})
    assert len(result.dropped) == 3


# Remarks


def test_remarks_lists_each_position_and_what_is_new_on_the_latest_date(tmp_path):
    write_day(tmp_path, DAY_1, [make_row("AAAA", Remarks=remarks("M"))])
    write_day(
        tmp_path,
        DAY_2,
        [make_row("AAAA", Remarks=remarks("X"), Sebelumnya=1045, Selisih=0)],
    )

    table = load_folder(tmp_path).remarks.set_index("position")

    assert list(table.index) == list(range(1, 31))
    assert set(table.loc[3, "characters"]) == {"M", "X"}
    assert table.loc[3, "new_on_latest"] == "X"
    assert table.loc[1, "characters"] == "-"
    assert table.loc[1, "new_on_latest"] == ""


def test_remarks_that_are_not_30_characters_give_one_warning_per_file(tmp_path):
    write_day(
        tmp_path,
        DAY_1,
        [
            make_row("AAAA", Remarks="-" * 29),
            make_row("BBBB", Remarks="-" * 31),
            make_row("CCCC"),
        ],
    )
    follows = {"Sebelumnya": 1045, "Selisih": 0}
    # A dropped row is counted too, because the Remarks table lists every row.
    write_day(
        tmp_path,
        DAY_2,
        [make_row("AAAA", Remarks="-", Volume=0, Nilai=0, **follows), make_row("BBBB", **follows)],
    )

    assert load_folder(tmp_path).warnings == (
        f"{DAY_1}.xlsx: Remarks values that are not 30 characters long: 2",
        f"{DAY_2}.xlsx: Remarks values that are not 30 characters long: 1",
    )


def test_remarks_includes_rows_that_are_then_dropped(tmp_path):
    dropped = make_row("BBBB", Remarks=remarks("U"), Volume=0, Nilai=0)
    write_day(tmp_path, DAY_1, [make_row("AAAA", Remarks=remarks("M")), dropped])

    table = load_folder(tmp_path).remarks.set_index("position")

    assert set(table.loc[3, "characters"]) == {"M", "U"}

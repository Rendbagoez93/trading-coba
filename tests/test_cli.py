"""Tests for idx_watchlist.cli."""

import runpy
from pathlib import Path

import pandas as pd
import pytest

from idx_watchlist.cli import main
from tests.fixtures.builders import make_row, write_day

CONFIG = (Path(__file__).parent / "fixtures" / "config.toml").read_text(encoding="utf-8")
DAY = "14 Des 2026"


@pytest.fixture
def config_path(tmp_path) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(CONFIG, encoding="utf-8")
    return path


@pytest.fixture
def raw_dir(tmp_path) -> Path:
    folder = tmp_path / "data" / "raw"
    folder.mkdir(parents=True)
    return folder


def check(config_path: Path) -> int:
    return main(["check"], config_path=config_path)


def test_check_on_good_files_returns_0_and_reports(config_path, raw_dir, capsys):
    write_day(
        raw_dir,
        DAY,
        [
            make_row("AAAA"),
            make_row("BBBB", **{"Open Price": 0, "First Trade": 0}),
            make_row("CCCC", Volume=0, Nilai=0),
        ],
    )

    assert check(config_path) == 0

    lines = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    assert "Files: 1, from 2026-12-14 to 2026-12-14" in lines
    assert "2026-12-14 3 1 2" in lines  # read, dropped, kept
    assert "total 3 1 2" in lines
    assert "volume 0 1" in lines
    assert "Kept rows with no open price: 1" in lines
    assert "Warnings: 0" in lines
    assert any("Remarks" in line and "not decoded" in line for line in lines)
    assert "30 '-' '-'" in lines


def test_check_with_warnings_only_returns_0_and_lists_them(config_path, raw_dir, capsys):
    write_day(raw_dir, DAY, [make_row("AAAA", Selisih=40)])

    assert check(config_path) == 0

    out = capsys.readouterr().out
    assert "Warnings: 1" in out
    assert "AAAA" in out


def test_check_output_is_ascii(config_path, raw_dir, capsys):
    text = "é" + "-" * 29
    write_day(raw_dir, DAY, [make_row("ÅÅÅÅ", Remarks=text, Selisih=40)])

    assert check(config_path) == 0

    assert capsys.readouterr().out.isascii()


def test_check_on_a_data_error_returns_1_without_a_traceback(config_path, raw_dir, capsys):
    assert check(config_path) == 1

    out, err = capsys.readouterr()
    assert "Data error: no .xlsx files" in err
    assert "Traceback" not in out + err


def test_check_on_a_config_error_returns_1_without_a_traceback(tmp_path, capsys):
    assert check(tmp_path / "missing.toml") == 1

    out, err = capsys.readouterr()
    assert "Config error: cannot read" in err
    assert "missing.toml" in err
    assert "Traceback" not in out + err


def test_python_dash_m_exits_with_the_return_value(monkeypatch):
    monkeypatch.setattr("idx_watchlist.cli.main", lambda: 3)

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("idx_watchlist", run_name="__main__")

    assert exit_info.value.code == 3


DAYS = [f"{day} Des 2026" for day in (14, 15, 16, 17, 18, 21, 22)]
CODES = ["AAAA", "BBBB", "CCCC", "DDDD"]
LABEL = "PIPELINE TEST; Special-status filter not applied"
# Every other day closes back at 1,000, so that each day follows on from the one before.
DOWN_DAY = {"Sebelumnya": 1045, "Penutupan": 1000, "Selisih": -45}


def write_days(raw_dir: Path, count: int = 7, start: int = 0, **changes) -> None:
    """Write made-up days `start` up to `count` of `DAYS`, the same four stocks each day."""
    for index in range(start, count):
        row = (DOWN_DAY if index % 2 else {}) | changes
        write_day(raw_dir, DAYS[index], [make_row(code, **row) for code in CODES])


def command(name: str, config_path: Path) -> int:
    return main([name], config_path=config_path)


def output_lines(capsys) -> list[str]:
    return [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]


def scorecard_lines(output: Path) -> list[str]:
    return (output / "scorecard.csv").read_text(encoding="utf-8").splitlines()


@pytest.fixture
def output(tmp_path) -> Path:
    return tmp_path / "output"


def test_run_writes_the_watchlist_of_the_latest_date(config_path, raw_dir, output, capsys):
    write_days(raw_dir)

    assert command("run", config_path) == 0

    assert sorted(path.name for path in output.iterdir()) == [
        "ranked_2026-12-22.csv",
        "watchlist_2026-12-22.csv",
    ]
    rows = (output / "watchlist_2026-12-22.csv").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 5
    for name in ("watchlist_2026-12-22.csv", "ranked_2026-12-22.csv"):
        assert list(pd.read_csv(output / name)["label"]) == [LABEL] * 4
    lines = output_lines(capsys)
    in_order = [
        "Data date: 2026-12-22",
        "Forecast date: 2026-12-23",
        "Label: PIPELINE TEST; Special-status filter not applied",
        "Notes",
        "Load warnings: 0",
        "Dropped at load, all files",
        "Rows on 2026-12-22 left after each stage",
        "Passed stage 1 (screener) 4",
        "Passed stage 2 (volatility) 4",
        "Rejected on 2026-12-22 (a stock with two reasons is counted in both)",
        "Regression training: 12 rows over 3 days",
        "Ranked stocks with no prediction: 0",
    ]
    positions = [lines.index(line) for line in in_order]
    assert positions == sorted(positions)
    table = next(i for i, line in enumerate(lines) if line.startswith("Rank Code"))
    assert table > positions[-1]
    assert any("watchlist_2026-12-22.csv" in line for line in lines[table:])


def test_run_builds_no_target_across_a_missing_file(config_path, raw_dir, capsys):
    write_days(raw_dir)
    (raw_dir / f"{DAYS[4]}.xlsx").unlink()  # 18 Des

    assert command("run", config_path) == 0

    lines = output_lines(capsys)
    assert any(line.startswith("Suspected missing day before 2026-12-21") for line in lines)
    # Volume surge starts on 17 Des, whose next file follows the gap. That leaves the four
    # rows of 21 Des. Without the gap there would be 8 rows over 2 days.
    assert any(line.startswith("Regression training: 4 rows over 1 ") for line in lines)


def test_run_output_is_ascii(config_path, raw_dir, capsys):
    write_day(raw_dir, DAY, [make_row("ÅÅÅÅ", Selisih=40)])

    assert command("run", config_path) == 0

    assert capsys.readouterr().out.isascii()


def test_run_when_every_stock_is_rejected_counts_the_reasons(config_path, raw_dir, output, capsys):
    write_days(raw_dir, Frekuensi=1)

    assert command("run", config_path) == 0

    lines = output_lines(capsys)
    assert "frequency below minimum 4" in lines
    assert "Passed stage 1 (screener) 0" in lines
    assert "No stocks on the watchlist." in lines
    for name in ("watchlist_2026-12-22.csv", "ranked_2026-12-22.csv"):
        assert len((output / name).read_text(encoding="utf-8").splitlines()) == 1


def test_run_on_a_day_when_nothing_traded(config_path, raw_dir, output, capsys):
    write_day(raw_dir, DAY, [make_row(code, Volume=0, Nilai=0) for code in CODES])

    assert command("run", config_path) == 0

    lines = output_lines(capsys)
    assert "volume 0 4" in lines
    assert "Traded on the data date 0" in lines
    assert len((output / "watchlist_2026-12-14.csv").read_text("utf-8").splitlines()) == 1


def test_score_without_earlier_picks_says_there_is_nothing_to_score(
    config_path, raw_dir, output, capsys
):
    write_days(raw_dir)

    assert command("score", config_path) == 0

    assert "Nothing to score" in capsys.readouterr().out
    assert not (output / "scorecard.csv").exists()


def test_score_records_each_pick_once_after_the_next_file(config_path, raw_dir, output, capsys):
    write_days(raw_dir, 6)
    assert command("run", config_path) == 0
    assert command("score", config_path) == 0
    assert "Waiting: no file after 2026-12-21 yet, 4 pick(s) not scored" in output_lines(capsys)
    assert not (output / "scorecard.csv").exists()

    write_days(raw_dir, start=6)
    assert command("score", config_path) == 0

    lines = output_lines(capsys)
    assert "New scorecard rows: 4" in lines
    assert "scored 4" in lines
    header, *rows = scorecard_lines(output)
    assert len(rows) == 4
    values = [dict(zip(header.split(","), row.split(","))) for row in rows]
    assert sorted(row["Kode Saham"] for row in values) == CODES
    for row in values:
        assert (row["data_date"], row["result_date"]) == ("2026-12-21", "2026-12-22")
        assert row["label"] == LABEL
        assert float(row["entry_open"]) == 1000
        assert float(row["Penutupan"]) == 1045
        assert float(row["gross_return"]) == pytest.approx(0.045)
        # 1.045 x 0.995378 - 1, worked out by hand.
        assert float(row["net_return"]) == pytest.approx(0.040170, abs=1e-6)

    assert command("score", config_path) == 0

    assert "New scorecard rows: 0" in output_lines(capsys)
    assert scorecard_lines(output) == [header, *rows]


def test_run_with_a_missing_column_writes_no_watchlist(config_path, raw_dir, output, capsys):
    row = make_row("AAAA")
    del row["Frekuensi"]
    write_day(raw_dir, DAY, [row])

    assert command("run", config_path) == 1

    out, err = capsys.readouterr()
    assert "Data error" in err and "Frekuensi" in err
    assert "Traceback" not in out + err
    assert not output.exists()


@pytest.mark.parametrize("name", ["watchlist_2026-12-22.csv", "ranked_2026-12-22.csv"])
def test_run_with_an_output_file_that_cannot_be_written(config_path, raw_dir, output, capsys, name):
    write_days(raw_dir)
    (output / name).mkdir(parents=True)  # a folder in the way, as a locked file would be

    assert command("run", config_path) == 1

    out, err = capsys.readouterr()
    assert name in err
    assert ".tmp" not in err  # the file the user knows, not the temporary one
    assert list(output.glob("*.tmp")) == []
    assert "Excel" in err
    assert "Traceback" not in out + err
    assert out == ""  # a failed write never looks like success


def test_score_with_a_scorecard_that_cannot_be_opened(config_path, raw_dir, output, capsys):
    write_days(raw_dir, 6)
    assert command("run", config_path) == 0
    write_days(raw_dir, start=6)
    (output / "scorecard.csv").mkdir()
    capsys.readouterr()

    assert command("score", config_path) == 1

    out, err = capsys.readouterr()
    assert "scorecard.csv" in err
    assert "Excel" in err
    assert "Traceback" not in out + err


def test_score_that_cannot_add_rows_does_not_report_success(
    config_path, raw_dir, output, capsys, monkeypatch
):
    def locked(new_rows, output_dir):
        raise PermissionError(13, "Permission denied", str(output_dir / "scorecard.csv"))

    write_days(raw_dir, 6)
    assert command("run", config_path) == 0
    write_days(raw_dir, start=6)
    monkeypatch.setattr("idx_watchlist.cli.append_scorecard", locked)
    capsys.readouterr()

    assert command("score", config_path) == 1

    out, err = capsys.readouterr()
    assert "scorecard.csv" in err
    assert "Excel" in err
    assert out == ""


def test_score_with_a_damaged_watchlist_names_the_file(config_path, raw_dir, output, capsys):
    write_days(raw_dir)
    output.mkdir()
    (output / "watchlist_2026-12-21.csv").write_text("data_date;label\n", encoding="utf-8")

    assert command("score", config_path) == 1

    out, err = capsys.readouterr()
    assert "Data error" in err and "watchlist_2026-12-21.csv" in err
    assert "Traceback" not in out + err

"""Tests for idx_watchlist.cli."""

import runpy
from pathlib import Path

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

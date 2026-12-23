"""Tests for idx_watchlist.config."""

import re
from datetime import date
from pathlib import Path

import pytest

from idx_watchlist.config import ConfigError, Tick, Tier, load_settings

PROJECT_CONFIG = Path(__file__).parents[1] / "config.toml"
VALID = (Path(__file__).parent / "fixtures" / "config.toml").read_text(encoding="utf-8")

TIER_200 = "{ max_price = 200,     ara_pct = 35, arb_pct = 7 }"


def write(folder: Path, text: str) -> Path:
    path = folder / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def changed(folder: Path, old: str, new: str) -> Path:
    assert VALID.count(old) == 1, old
    return write(folder, VALID.replace(old, new))


def test_project_config_loads():
    s = load_settings(PROJECT_CONFIG)

    assert s.capital_idr == 1_000_000
    assert s.limits_valid_until == date(2026, 12, 31)


def test_every_value_is_read(tmp_path):
    s = load_settings(write(tmp_path, VALID))

    assert (s.capital_idr, s.lot_size) == (1_000_000, 100)
    assert (s.buy_pct, s.sell_pct) == (0.1815, 0.2815)
    assert (s.min_value_idr, s.min_frequency, s.min_price) == (10_000_000_000, 1000, 100)
    assert s.min_volatility_pct == 1.5
    assert s.exclude_symbols == ()
    assert (s.ewma_lambda, s.min_days_for_ewma) == (0.94, 20)
    assert (s.volume_window, s.min_volume_days) == (20, 3)
    assert (s.pipeline_test_below_days, s.top_n) == (120, 10)
    assert s.limits_valid_until == date(2026, 12, 31)
    assert s.tiers[0] == Tier(max_price=10, ara_pct=None, ara_idr=1, arb_pct=None, arb_idr=1)
    assert s.tiers[2] == Tier(max_price=200, ara_pct=35, ara_idr=None, arb_pct=7, arb_idr=None)
    assert len(s.tiers) == 5
    assert s.ticks[0] == Tick(below=200, size=1)
    assert len(s.ticks) == 5


def test_a_file_saved_with_a_utf8_bom_loads(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(VALID, encoding="utf-8-sig")

    assert load_settings(path).capital_idr == 1_000_000


def test_relative_folders_start_at_the_config_folder(tmp_path):
    s = load_settings(write(tmp_path, VALID))

    assert s.raw_dir == tmp_path / "data" / "raw"
    assert s.output_dir == tmp_path / "output"


def test_absolute_folder_is_kept(tmp_path):
    elsewhere = (tmp_path / "elsewhere").as_posix()

    s = load_settings(changed(tmp_path, 'raw_dir = "data/raw"', f"raw_dir = '{elsewhere}'"))

    assert s.raw_dir == tmp_path / "elsewhere"


def test_exclude_symbols_are_trimmed_and_upper_cased(tmp_path):
    path = changed(tmp_path, "exclude_symbols = []", 'exclude_symbols = [" goto "]')

    assert load_settings(path).exclude_symbols == ("GOTO",)


@pytest.mark.parametrize(
    ("old", "new", "named"),
    [
        ("[fees]\nbuy_pct = 0.1815\nsell_pct = 0.2815\n", "", "fees"),
        ("buy_pct = 0.1815", "buy_pct = -1", "fees.buy_pct"),
        ("sell_pct = 0.2815", "sell_pct = 100", "fees.sell_pct"),
        ("sell_pct = 0.2815\n", "", "fees.sell_pct"),
        ("lot_size = 100", "lot_size = 0", "capital.lot_size"),
        ("amount_idr = 1_000_000", "amount_idr = 1_000_000.5", "capital.amount_idr"),
        ("amount_idr = 1_000_000", "amount_idr = true", "capital.amount_idr"),
        ("min_price = 100", "min_price = -1", "filters.min_price"),
        ("min_frequency = 1000", 'min_frequency = "1000"', "filters.min_frequency"),
        ("min_volatility_pct = 1.5", "min_volatility_pct = nan", "filters.min_volatility_pct"),
        ("exclude_symbols = []", 'exclude_symbols = "GOTO"', "filters.exclude_symbols"),
        ("exclude_symbols = []", "exclude_symbols = [1]", "filters.exclude_symbols"),
        ("ewma_lambda = 0.94", "ewma_lambda = 1.5", "volatility.ewma_lambda"),
        ("ewma_lambda = 0.94", "ewma_lambda = 0", "volatility.ewma_lambda"),
        ("top_n = 10", "top_n = 0", "output.top_n"),
        ("min_volume_days = 3", "min_volume_days = 21", "model.min_volume_days"),
        ('raw_dir = "data/raw"', "raw_dir = 5", "data.raw_dir"),
        ('raw_dir = "data/raw"', 'raw_dir = ""', "data.raw_dir"),
        ("valid_until = 2026-12-31", 'valid_until = "2026-12-31"', "price_limits.valid_until"),
        (
            "valid_until = 2026-12-31",
            "valid_until = 2026-12-31T00:00:00",
            "price_limits.valid_until",
        ),
    ],
)
def test_bad_value_names_the_key(tmp_path, old, new, named):
    with pytest.raises(ConfigError, match=re.escape(named)):
        load_settings(changed(tmp_path, old, new))


@pytest.mark.parametrize(
    ("old", "new", "named"),
    [
        ("max_price = 14,", "max_price = 10,", "price_limits.tiers"),
        ("max_price = 200,", "max_price = 6000,", "price_limits.tiers"),
        ("below = 500,", "below = 200,", "ticks.table"),
        ("below = 2000,", "below = 400,", "ticks.table"),
    ],
)
def test_tiers_and_ticks_must_ascend(tmp_path, old, new, named):
    with pytest.raises(ConfigError, match=re.escape(named)):
        load_settings(changed(tmp_path, old, new))


@pytest.mark.parametrize(
    ("limits", "named"),
    [
        ("ara_pct = 35, arb_pct = 7, arb_idr = 1", "arb_pct"),
        ("ara_pct = 35", "arb_pct"),
        ("ara_pct = 35, ara_idr = 1, arb_pct = 7", "ara_pct"),
        ("arb_pct = 7", "ara_pct"),
        ("ara_pct = 35, arb_pct = 100", "arb_pct"),
        ("ara_pct = 0, arb_pct = 7", "ara_pct"),
    ],
)
def test_bad_tier_limits(tmp_path, limits, named):
    path = changed(tmp_path, TIER_200, f"{{ max_price = 200, {limits} }}")

    with pytest.raises(ConfigError, match=re.escape(named)):
        load_settings(path)


@pytest.mark.parametrize(
    ("old", "new", "named"),
    [
        ("below = 200,     size = 1", "below = 200,     size = 0", "ticks.table[0].size"),
        ("below = 200,     size = 1", "below = 200", "ticks.table[0].size"),
        # 201 is not a multiple of the next band's Rp2, so rounding up could give an off-tick price.
        ("below = 200,     size = 1", "below = 201,     size = 1", "ticks.table[0].below"),
    ],
)
def test_bad_tick_rows(tmp_path, old, new, named):
    with pytest.raises(ConfigError, match=re.escape(named)):
        load_settings(changed(tmp_path, old, new))


@pytest.mark.parametrize("key", ["tiers", "table"])
def test_empty_tiers_or_ticks(tmp_path, key):
    text = re.sub(rf"{key} = \[.*?\n\]", f"{key} = []", VALID, flags=re.DOTALL)
    assert text != VALID

    with pytest.raises(ConfigError, match=key):
        load_settings(write(tmp_path, text))


def test_missing_file_names_the_file(tmp_path):
    with pytest.raises(ConfigError, match="nowhere.toml"):
        load_settings(tmp_path / "nowhere.toml")


def test_unreadable_file_names_the_file(tmp_path):
    folder = tmp_path / "folder.toml"
    folder.mkdir()

    with pytest.raises(ConfigError, match="folder.toml"):
        load_settings(folder)


@pytest.mark.parametrize("content", [b"[data\n", b"# \xff\n"])
def test_invalid_toml_names_the_file(tmp_path, content):
    path = tmp_path / "broken.toml"
    path.write_bytes(content)

    with pytest.raises(ConfigError, match="broken.toml"):
        load_settings(path)

"""Reads and validates config.toml."""

import math
import tomllib
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path


class ConfigError(ValueError):
    """The config file cannot be read, or a setting in it is missing or wrong."""


@dataclass(frozen=True)
class Tier:
    """Price limits for closes up to and including max_price."""

    max_price: int
    ara_pct: float | None
    ara_idr: float | None
    arb_pct: float | None
    arb_idr: float | None


@dataclass(frozen=True)
class Tick:
    """Prices under `below` move in steps of `size`."""

    below: int
    size: int


@dataclass(frozen=True)
class Settings:
    raw_dir: Path
    output_dir: Path
    capital_idr: int
    lot_size: int
    buy_pct: float  # percent, as in config.toml
    sell_pct: float
    min_value_idr: int
    min_frequency: int
    min_price: int
    min_volatility_pct: float
    exclude_symbols: tuple[str, ...]
    ewma_lambda: float
    min_days_for_ewma: int
    volume_window: int
    min_volume_days: int
    pipeline_test_below_days: int
    top_n: int
    limits_valid_until: date
    tiers: tuple[Tier, ...]
    ticks: tuple[Tick, ...]


def load_settings(path: Path) -> Settings:
    """Read the config file. Relative folders start at the config file's folder."""
    try:
        # utf-8-sig also accepts the byte order mark that some Windows editors write.
        data = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error}") from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from error

    folders = _section(data, "data")
    capital = _section(data, "capital")
    fees = _section(data, "fees")
    filters = _section(data, "filters")
    volatility = _section(data, "volatility")
    model = _section(data, "model")
    output = _section(data, "output")
    limits = _section(data, "price_limits")
    ticks = _section(data, "ticks")

    volume_window = _integer(model, "model", "volume_window", 1)
    min_volume_days = _integer(model, "model", "min_volume_days", 1)
    if min_volume_days > volume_window:
        raise ConfigError("model.min_volume_days must not be above model.volume_window")

    ewma_lambda = _number(volatility, "volatility", "ewma_lambda")
    if not 0 < ewma_lambda < 1:
        raise ConfigError(f"volatility.ewma_lambda must be between 0 and 1, not {ewma_lambda}")

    valid_until = _value(limits, "price_limits", "valid_until")
    if type(valid_until) is not date:
        raise ConfigError(f"price_limits.valid_until must be a date, not {valid_until!r}")

    return Settings(
        raw_dir=_folder(folders, "raw_dir", path.parent),
        output_dir=_folder(folders, "output_dir", path.parent),
        capital_idr=_integer(capital, "capital", "amount_idr", 1),
        lot_size=_integer(capital, "capital", "lot_size", 1),
        buy_pct=_fee(fees, "buy_pct"),
        sell_pct=_fee(fees, "sell_pct"),
        min_value_idr=_integer(filters, "filters", "min_value_idr", 0),
        min_frequency=_integer(filters, "filters", "min_frequency", 0),
        min_price=_integer(filters, "filters", "min_price", 0),
        min_volatility_pct=_not_negative(filters, "filters", "min_volatility_pct"),
        exclude_symbols=_symbols(filters),
        ewma_lambda=ewma_lambda,
        min_days_for_ewma=_integer(volatility, "volatility", "min_days_for_ewma", 1),
        volume_window=volume_window,
        min_volume_days=min_volume_days,
        pipeline_test_below_days=_integer(model, "model", "pipeline_test_below_days", 0),
        top_n=_integer(output, "output", "top_n", 1),
        limits_valid_until=valid_until,
        tiers=_tiers(limits),
        ticks=_ticks(ticks),
    )


def _section(data: dict, name: str) -> dict:
    section = data.get(name)
    if not isinstance(section, dict):
        raise ConfigError(f"section [{name}] is missing")
    return section


def _value(table: dict, where: str, key: str) -> object:
    if key not in table:
        raise ConfigError(f"{where}.{key} is missing")
    return table[key]


def _integer(table: dict, where: str, key: str, minimum: int) -> int:
    value = _value(table, where, key)
    # `type` rather than `isinstance`, because true and false are also ints.
    if type(value) is not int or value < minimum:
        raise ConfigError(
            f"{where}.{key} must be a whole number of at least {minimum}, not {value!r}"
        )
    return value


def _number(table: dict, where: str, key: str) -> float:
    value = _value(table, where, key)
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ConfigError(f"{where}.{key} must be a number, not {value!r}")
    return value


def _not_negative(table: dict, where: str, key: str) -> float:
    value = _number(table, where, key)
    if value < 0:
        raise ConfigError(f"{where}.{key} must not be negative, not {value}")
    return value


def _fee(fees: dict, key: str) -> float:
    value = _not_negative(fees, "fees", key)
    if value >= 100:
        raise ConfigError(f"fees.{key} is a percentage and must be below 100, not {value}")
    return value


def _folder(folders: dict, key: str, base: Path) -> Path:
    value = _value(folders, "data", key)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"data.{key} must be a folder path, not {value!r}")
    return base / value


def _symbols(filters: dict) -> tuple[str, ...]:
    value = _value(filters, "filters", "exclude_symbols")
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ConfigError(f"filters.exclude_symbols must be a list of stock codes, not {value!r}")
    return tuple(code.strip().upper() for code in value)


def _rows(table: dict, where: str, key: str) -> list[dict]:
    rows = _value(table, where, key)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ConfigError(f"{where}.{key} must be a list of entries and must not be empty")
    return rows


def _limit(row: dict, where: str, side: str) -> tuple[float | None, float | None]:
    """The (percent, rupiah) pair for `ara` or `arb`. Exactly one of them is set."""
    pct_key, idr_key = f"{side}_pct", f"{side}_idr"
    if (pct_key in row) == (idr_key in row):
        raise ConfigError(f"{where} needs exactly one of {pct_key} or {idr_key}")
    key = pct_key if pct_key in row else idr_key
    value = _number(row, where, key)
    if value <= 0:
        raise ConfigError(f"{where}.{key} must be above 0, not {value}")
    # A fall of 100% or more would leave no price at all.
    if key == "arb_pct" and value >= 100:
        raise ConfigError(f"{where}.{key} must be below 100, not {value}")
    return (value, None) if key == pct_key else (None, value)


def _tiers(limits: dict) -> tuple[Tier, ...]:
    tiers = []
    for index, row in enumerate(_rows(limits, "price_limits", "tiers")):
        where = f"price_limits.tiers[{index}]"
        max_price = _integer(row, where, "max_price", 1)
        tiers.append(Tier(max_price, *_limit(row, where, "ara"), *_limit(row, where, "arb")))
    if any(low.max_price >= high.max_price for low, high in pairwise(tiers)):
        raise ConfigError("price_limits.tiers must be in ascending order of max_price")
    return tuple(tiers)


def _ticks(section: dict) -> tuple[Tick, ...]:
    ticks = []
    for index, row in enumerate(_rows(section, "ticks", "table")):
        where = f"ticks.table[{index}]"
        ticks.append(
            Tick(_integer(row, where, "below", 1), _integer(row, where, "size", 1)),
        )
    if any(low.below >= high.below for low, high in pairwise(ticks)):
        raise ConfigError("ticks.table must be in ascending order of below")
    # Rounding can land exactly on a boundary, which must be a valid price on both sides.
    for index, (low, high) in enumerate(pairwise(ticks)):
        if low.below % low.size or low.below % high.size:
            raise ConfigError(
                f"ticks.table[{index}].below must be a multiple of its own and the next size"
            )
    return tuple(ticks)

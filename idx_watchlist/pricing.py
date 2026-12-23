"""Ticks, fees and price limits.

Prices are calculated with Decimal. With floats, an exact limit such as 186 can become
186.00000000000003 and round up to 187.
"""

from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from idx_watchlist.config import Settings


def tick_size(price: float, s: Settings) -> int:
    """The tick for a price, taken from the first band it is below."""
    for tick in s.ticks:
        if price < tick.below:
            return tick.size
    raise ValueError(f"no tick size in config.toml for price {price}")


def round_to_tick(price: Decimal, up: bool, s: Settings) -> int:
    """The nearest valid price at or above `price` if `up`, else at or below it."""
    # config.py checks that each band boundary is a multiple of both neighbouring ticks,
    # so the result stays valid even when it lands in the next band.
    size = tick_size(price, s)
    rounding = ROUND_CEILING if up else ROUND_FLOOR
    return int((price / size).to_integral_value(rounding=rounding)) * size


def lot_cost(price: int, s: Settings) -> float:
    """Cash needed for one lot, buy fee included."""
    return float(_decimal(price) * s.lot_size * (1 + _fraction(s.buy_pct)))


def break_even(entry: int, s: Settings) -> int:
    """The lowest valid exit price that does not lose money after both fees."""
    exact = _decimal(entry) * (1 + _fraction(s.buy_pct)) / (1 - _fraction(s.sell_pct))
    return round_to_tick(exact, True, s)


def net_return(gross: float, s: Settings) -> float:
    """A price return after both fees. All values are fractions."""
    return (1 + gross) * (1 - s.sell_pct / 100) / (1 + s.buy_pct / 100) - 1


def price_limits(close: int, forecast_date: date, s: Settings) -> tuple[int, int] | None:
    """Estimated (ARA, ARB) for the day after `close`, rounded inward to a valid tick.

    Returns None when the forecast date is after the limits in config.toml expire.
    """
    if forecast_date > s.limits_valid_until:
        return None
    tier = next((t for t in s.tiers if close <= t.max_price), None)
    if tier is None:
        raise ValueError(f"no price limit tier in config.toml for close {close}")

    price = _decimal(close)
    if tier.ara_idr is None:
        upper = price * (1 + _fraction(tier.ara_pct))
    else:
        upper = price + _decimal(tier.ara_idr)
    if tier.arb_idr is None:
        lower = price * (1 - _fraction(tier.arb_pct))
    else:
        lower = price - _decimal(tier.arb_idr)

    return round_to_tick(upper, False, s), round_to_tick(lower, True, s)


def _decimal(value: float) -> Decimal:
    # Through str, so floats keep their written digits and numpy numbers are accepted.
    return Decimal(str(value))


def _fraction(percent: float) -> Decimal:
    return _decimal(percent) / 100

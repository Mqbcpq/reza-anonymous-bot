import pytest

from core.market import _timestamp, convert_usdt_quote


def test_usdt_quote_conversion_uses_independent_local_rates():
    price_toman, price_usd = convert_usdt_quote(
        price_usdt=100.0,
        usdt_toman=61000.0,
        usd_toman=60000.0,
    )
    assert price_toman == 6_100_000.0
    assert price_usd == pytest.approx(101.6666666667)


@pytest.mark.parametrize(
    "price_usdt,usdt_toman,usd_toman",
    [(0, 61000, 60000), (1, 0, 60000), (1, 61000, -1)],
)
def test_market_conversion_rejects_non_positive_values(price_usdt, usdt_toman, usd_toman):
    with pytest.raises(ValueError):
        convert_usdt_quote(price_usdt, usdt_toman, usd_toman)

@pytest.mark.parametrize(
    "price_usdt,usdt_toman,usd_toman",
    [(float("nan"), 61000, 60000), (float("inf"), 61000, 60000),
     (100, float("inf"), 60000), (100, 61000, float("nan"))],
)
def test_market_conversion_rejects_non_finite_values(price_usdt, usdt_toman, usd_toman):
    with pytest.raises(ValueError):
        convert_usdt_quote(price_usdt, usdt_toman, usd_toman)

from datetime import timezone


def test_source_timestamp_normalizes_naive_utc():
    value = _timestamp({"updated_utc": "2026-12-15T12:00:00"})
    assert value.tzinfo == timezone.utc
    assert value.isoformat() == "2026-12-15T12:00:00+00:00"


def test_source_timestamp_requires_value():
    with pytest.raises(ValueError):
        _timestamp({})

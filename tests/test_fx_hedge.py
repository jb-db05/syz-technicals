"""FX page – hedging cost from 3-month forward points (syztech/report/fx.py `hedge_factors`)."""
import pandas as pd
import pytest

from syztech.report.fx import hedge_factors

D = pd.bdate_range("2026-12-01", periods=10)
FWD = pd.DataFrame([dict(ticker="EUR3M BGN Curncy", base="EUR", quote="USD", decimals=4),
                    dict(ticker="JPY3M BGN Curncy", base="USD", quote="JPY", decimals=2)])


def P(eur_pts=50.0, jpy_pts=-100.0, days=D):
    c = lambda v: pd.Series(v, index=days)
    return {"EURUSD BGN Curncy": c(1.10), "EUR3M BGN Curncy": c(eur_pts), "USDJPY BGN Curncy": c(150.0), "JPY3M BGN Curncy": c(jpy_pts)}


def test_forward_over_spot_per_currency():
    g, out = hedge_factors(P(), FWD, D[-1])
    assert out == [] and g["USD"] == 1.0
    assert g["EUR"] == pytest.approx(1.105 / 1.10)            # EURUSD forward 1.1050 – USD per EUR
    assert g["JPY"] == pytest.approx(150 / 149)               # USDJPY forward 149.00 – inverted to USD per JPY


def test_cross_hedge_is_ratio_of_usd_legs():
    g, _ = hedge_factors(P(), FWD, D[-1])
    eur_into_jpy = g["EUR"] / g["JPY"] - 1                    # EURJPY forward ÷ spot − 1
    assert eur_into_jpy == pytest.approx((1.105 * 149) / (1.10 * 150) - 1)
    assert g["USD"] / g["JPY"] - 1 < 0                         # USD hedged into JPY costs (JPY at a forward premium)


def test_points_on_the_wrong_scale_are_left_out():
    g, out = hedge_factors(P(eur_pts=5000.0), FWD, D[-1])     # 0.50 → +180% a year: not a 3-month point quote
    assert "EUR" not in g and out == ["EUR"]


def test_stale_or_missing_points_are_left_out():
    p = P(); p["EUR3M BGN Curncy"] = p["EUR3M BGN Curncy"].iloc[:1]
    g, out = hedge_factors(p, FWD, D[-1] + pd.Timedelta(days=20))
    assert out == ["EUR", "JPY"]
    del p["JPY3M BGN Curncy"]
    assert "JPY" in hedge_factors(p, FWD, D[-1])[1]

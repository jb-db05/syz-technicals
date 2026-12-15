"""Breakouts and breakdowns (syztech/trend/breakout.py): one test per condition, both sides, both clocks."""
import numpy as np
import pandas as pd

from syztech.trend.breakout import DAILY, WEEKLY, base_break, breakout, breakouts, level_break

WARM_UP = ((30, 0.10), (30, -0.10))      # 60 weeks so the swing threshold exists before the legs


def path(*legs, start=100.0, seed=0, per=1):
    """Closes from (weeks, total % move) legs with small noise; per = closes per week (1 weekly, 5 daily)."""
    rng = np.random.default_rng(seed)
    v = [start]
    for weeks, move in WARM_UP + legs:
        n = weeks * per
        step = (1 + move) ** (1 / n)
        for _ in range(n):
            v.append(v[-1] * step)
    v = np.array(v) * np.exp(rng.normal(0, 0.004 / np.sqrt(per), len(v)))
    idx = pd.date_range("2021-01-08", periods=len(v), freq="7D" if per == 1 else "B")
    return pd.Series(v, index=idx)


def mirror(legs):
    """The same legs the other way up: +30% becomes the move that undoes it."""
    return [(w, 1 / (1 + m) - 1) for w, m in legs]


CEILING = [(30, 0.30), (10, -0.20), (20, 0.25), (10, -0.20), (20, 0.24), (10, -0.15)]   # highs ~52 and ~22 weeks back


def ceiling(tail, **kw):
    return path(*CEILING, *tail, **kw)


def floor(tail, **kw):
    return path(*mirror(CEILING), *mirror(tail), **kw)


# ── bullish breakout (weekly) ─────────────────────────────────────────────────────────────────────────────────────
def test_base_and_resistance_breakout_two_weeks_ago():
    out = breakout(ceiling([(8, 0.12), (2, 0.08)]))
    assert out["bo"] == "A+B" and out["bo_wk"] <= 3 and out["bo_up"] > 0.02 and out["bo_age"] >= 13
    assert "bd" not in out


def test_resistance_only_when_last_touch_is_recent():
    w = path((30, 0.30), (10, -0.20), (30, 0.265), (4, -0.10), (3, 0.07), (2, 0.10))
    assert base_break(w) is None
    r = level_break(w)
    assert r is not None and r.touches >= 2


def test_steady_uptrend_is_not_a_breakout():
    assert breakout(path((150, 1.5))) == {}


def test_break_older_than_four_weeks_is_dropped():
    assert "bo" not in breakout(ceiling([(8, 0.12), (2, 0.08), (6, 0.03)]))


def test_failed_break_is_dropped():
    assert "bo" not in breakout(ceiling([(8, 0.12), (2, 0.08), (2, -0.10)]))


def test_break_needs_two_percent_confirmation():
    w = ceiling([(8, 0.12)])
    lv = w.iloc[-60:-9].max()
    w = pd.concat([w, pd.Series([lv * 1.01], index=[w.index[-1] + pd.Timedelta(days=7)])])
    assert "bo" not in breakout(w)


# ── bearish breakdown (weekly): the mirror image ──────────────────────────────────────────────────────────────────
def test_base_and_support_breakdown_two_weeks_ago():
    out = breakout(floor([(8, 0.12), (2, 0.12)]))
    assert out["bd"] == "A+B" and out["bd_wk"] <= 3 and out["bd_up"] < -0.02 and out["bd_age"] >= 13
    assert "bo" not in out


def test_steady_downtrend_is_not_a_breakdown():
    assert breakout(path((150, -0.6))) == {}


def test_breakdown_older_than_four_weeks_is_dropped():
    assert "bd" not in breakout(floor([(8, 0.12), (2, 0.08), (6, 0.03)]))


def test_failed_breakdown_is_dropped():
    # back above the support after the break
    assert "bd" not in breakout(floor([(8, 0.12), (2, 0.08), (2, -0.10)]))


def test_breakdown_needs_two_percent_confirmation():
    w = floor([(8, 0.12)])
    lv = w.iloc[-60:-9].min()
    w = pd.concat([w, pd.Series([lv * 0.99], index=[w.index[-1] + pd.Timedelta(days=7)])])
    assert "bd" not in breakout(w)


def test_breakdown_level_is_the_lowest_of_the_two():
    w = floor([(8, 0.12), (2, 0.12)])
    out = breakout(w)
    assert out["bd_lv"] <= w.iloc[-70:-12].min() * 1.0001


# ── daily clock: the same rules with every window × 5 ─────────────────────────────────────────────────────────────
def test_daily_breakout_and_breakdown():
    up = breakouts(ceiling([(8, 0.12), (2, 0.08)], per=5), DAILY)
    dn = breakouts(floor([(8, 0.12), (2, 0.12)], per=5), DAILY)
    assert up.get("bo") in ("A", "B", "A+B") and up["bo_wk"] <= 19 and up["bo_age"] >= 65 and "bd" not in up
    assert dn.get("bd") in ("A", "B", "A+B") and dn["bd_wk"] <= 19 and dn["bd_age"] >= 65 and "bo" not in dn


def test_daily_break_older_than_twenty_days_is_dropped():
    assert "bo" not in breakouts(ceiling([(8, 0.12), (2, 0.08), (6, 0.03)], per=5), DAILY)


def test_series_with_negative_values_is_not_screened():
    w = ceiling([(8, 0.12), (2, 0.08)]) - 200
    assert breakouts(w, WEEKLY) == {}

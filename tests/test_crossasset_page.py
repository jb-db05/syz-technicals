"""Cross-Asset Technicals page: watch list distances and the bottom-signal conditions."""
import numpy as np
import pandas as pd

from syztech.report.crossasset import bottom_signal, one_month_move, watch


def _walk(n=300, seed=1):
    r = np.random.default_rng(seed).normal(0, 0.01, n)
    return pd.Series(100 * np.exp(np.cumsum(r)), index=pd.bdate_range("2025-01-01", periods=n))


def test_watch_picks_the_nearest_unbroken_level_in_one_month_moves():
    s = _walk()
    c = float(s.iloc[-1])
    w = watch(s, {"support": c * 0.98, "resistance": c * 1.10, "support_origin": "swing low"})
    m = one_month_move(s)
    assert w["kind"] == "support" and abs(w["units"] - round(abs(np.log(1 / 0.98)) / m, 2)) < 1e-9
    # a support above the close is already broken: not a watch level
    assert watch(s, {"support": c * 1.01}) is None


def test_watch_needs_positive_values():
    s = _walk() - 200                                   # negative series (e.g. a curve spread): no one-month move
    assert one_month_move(s) is None and watch(s, {"support": -150.0}) is None


def _frame(st, up, dn):
    d = pd.bdate_range("2026-10-01", periods=len(st))
    return pd.DataFrame({"date": d, "ST": st, "upvol": up, "dnvol": dn})


def test_bottom_signal_conditions():
    n = 40
    st = [80] * 20 + [64] + [70] * (n - 21)            # oversold low of 64 inside the last 30 sessions
    up, dn = [50.0] * n, [50.0] * n
    up[30], dn[30] = 85.0, 15.0                         # an 80% up day after the low, not two in a row
    d = _frame(st, up, dn)
    idx = d.date
    S = {"VIX Index": pd.Series(30.0, index=idx), "VIX3M Index": pd.Series(18.0, index=idx)}   # VIX − VIX3M = 12
    b = bottom_signal(d, S)
    assert b["c"] == ["MET", "PARTLY MET", "CLOSE – NOT YET TRIGGERED"] and b["st_min"] == 64
    up[31], dn[31] = 85.0, 15.0                         # second consecutive 80% up day: demand trigger
    assert bottom_signal(_frame(st, up, dn), S)["c"][2] == "MET"
    S["VIX Index"] = pd.Series(20.0, index=idx)         # no pessimism: demand cannot fire
    assert bottom_signal(_frame(st, up, dn), S)["c"][1:] == ["NOT MET", "CLOSE – NOT YET TRIGGERED"]


def test_breaks_reports_a_fresh_breakdown_and_nothing_on_a_quiet_series():
    from syztech.report.crossasset import breaks
    n = 400
    idx = pd.bdate_range("2025-01-01", periods=n)
    base = 100 + 2 * np.sin(np.arange(n) / 9.0)               # a range around 100 for most of the history
    s = pd.Series(base, index=idx)
    assert breaks(s) is None
    s.iloc[-10:] = np.linspace(96, 90, 10)                    # first close below the 52-week low 10 sessions ago
    b = breaks(s)
    assert b and "bd" in b and b["bd"]["up"] < -0.02 and b["bd"]["n"] <= 10 and "bo" not in b


def test_breaks_skips_series_with_values_at_or_below_zero():
    from syztech.report.crossasset import breaks
    s = pd.Series(np.linspace(-1, 1, 300), index=pd.bdate_range("2025-01-01", periods=300))
    assert breaks(s) is None


def test_changes_are_counted_from_the_previous_edition(tmp_path):
    from syztech.report.crossasset import previous_edition, record_edition
    f = tmp_path / "e.txt"
    asof = pd.Timestamp("2026-12-14")
    assert previous_edition(asof, f) == pd.Timestamp("2026-12-07")      # nothing recorded: a week earlier
    record_edition(pd.Timestamp("2026-12-04"), f); record_edition(asof, f); record_edition(asof, f)
    assert f.read_text().split() == ["2026-12-04", "2026-12-14"]
    assert previous_edition(asof, f) == pd.Timestamp("2026-12-04")

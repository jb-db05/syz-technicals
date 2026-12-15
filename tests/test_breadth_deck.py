"""The deck's breadth charts rebuilt from the archive: falls from 52-week highs, thrusts, Short-Term troughs, VD table."""
import numpy as np
import pandas as pd

from syztech.crossasset.breadth_deck import drawdowns, regime_table, st_troughs, thrusts


def _idx(n):
    return pd.bdate_range("2010-01-01", periods=n)


def test_falls_are_measured_from_52_week_highs_and_need_15_percent():
    up = np.linspace(100, 200, 300)
    v = np.concatenate([up, np.linspace(200, 160, 40), np.linspace(160, 230, 300),      # –20%: an episode
                        np.linspace(230, 205, 30), np.linspace(205, 260, 200)])        # –11%: not one
    e = drawdowns(pd.Series(v, index=_idx(len(v))))
    assert len(e) == 1 and abs(e[0]["fall"] + 0.20) < 1e-9


def test_thrust_needs_a_washout_within_ten_sessions_and_a_new_one_before_the_next():
    s = np.r_[[50.0] * 30, [30.0] * 12, [80.0] * 15, [50.0] * 20, [80.0] * 15]   # one washout, two rallies
    e, ev = thrusts(pd.Series(s, index=_idx(len(s))), 61.5)
    assert len(ev) == 1


def test_short_term_troughs_are_local_lows_at_or_below_70_and_30_sessions_apart():
    v = np.full(200, 85.0)
    v[50], v[60], v[120] = 66, 64, 69                       # 50 and 60 too close: only the lower one counts
    st = pd.Series(v, index=pd.bdate_range("2024-01-01", periods=200))
    tr = st_troughs(st)
    assert [st[t] for t in tr] == [64, 69]


def test_regime_table_uses_the_previous_session_state():
    i = _idx(6)
    d = pd.DataFrame({"px": [100, 110, 99, 99, 108.9, 108.9], "VD": [60, 40, 40, 60, 60, 60], "VS": [40, 60, 60, 40, 40, 40]}, index=i)
    t = regime_table(d, start="2009-01-01")
    assert t["t_above"] == 0.6 and t["t_below"] == 0.4      # states of sessions 1–5: above, below, below, above, above

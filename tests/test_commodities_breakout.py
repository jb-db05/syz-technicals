"""Commodities page: breakout / breakdown fields passed to the page (screen filter, syztech/trend/breakout.py)."""
import pandas as pd

from syztech.report.commodities import _breaks, screen
from tests.test_breakout import ceiling, path


def test_daily_breakout_fields_for_the_page():
    s = ceiling([(8, 0.12), (2, 0.08)], per=5)
    out = screen(s, weekly=False)
    assert set(out) == {"bo"}
    b = out["bo"]
    assert b["unit"] == "day" and b["n"] <= 15 and b["up"] > 0.02 and b["lv"] > 0
    assert pd.Timestamp(b["d0"]) < pd.Timestamp(b["d"]) <= s.index[-1]
    assert _breaks(out) == [dict(level=b["lv"], first=b["d0"], up=True)]


def test_breakdown_is_the_mirror_on_the_inverse_series():
    s = 10000 / ceiling([(8, 0.12), (2, 0.08)], per=5)
    out = screen(s, weekly=False)
    assert set(out) == {"bd"} and out["bd"]["up"] < -0.02 and _breaks(out)[0]["up"] is False


def test_weekly_series_read_on_weekly_closes():
    w = ceiling([(8, 0.12), (2, 0.08)])
    out = screen(w, weekly=True)
    assert out["bo"]["unit"] == "week" and out["bo"]["n"] <= 3


def test_nothing_fires_in_a_steady_trend():
    assert screen(path((150, 1.5), per=5), weekly=False) == {}

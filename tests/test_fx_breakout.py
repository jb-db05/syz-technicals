"""FX page – breakout / breakdown screen (syztech/report/fx.py `breaks_of`) and the level line in the chart."""
from syztech.charts.deck_chart import deck_chart
from syztech.report.fx import breaks_of

from .test_breakout import ceiling, floor


def test_fx_breakout_fields():
    b = breaks_of(ceiling([(2, 0.40)], per=5))
    assert len(b) == 1 and b[0]["up"] and b[0]["days"] <= 20 and b[0]["beyond"] > 0.02
    assert b[0]["type"] in ("A", "B", "A+B") and b[0]["first"] < b[0]["d"]


def test_fx_breakdown_fields():
    b = breaks_of(floor([(2, 0.40)], per=5))
    assert len(b) == 1 and not b[0]["up"] and b[0]["beyond"] < -0.02


def test_fx_quiet_series_has_no_break():
    assert breaks_of(ceiling([(4, -0.05)], per=5)) == []


def test_chart_draws_the_broken_level(tmp_path):
    s = ceiling([(2, 0.40)], per=5)
    b = breaks_of(s)
    out = deck_chart(s, {"ticker": "TEST", "name": "Test", "decimals": 2}, tmp_path / "c.png", badge=None,
                     badge_kind="mechanical", page="a4", breaks=b)
    assert out.exists() and out.stat().st_size > 10_000

import pandas as pd

from syztech.report.sectorstyle import _where, breakout_rows


def _df():
    return pd.DataFrame([
        dict(ticker="A", name="S&P 500 Energy", group="US Sectors", bo="A", bo_wk=3, bo_up=0.04, bd=None, bd_wk=None, bd_up=None),
        dict(ticker="B", name="US Growth ÷ Value", group="Style Ratios", bo="B", bo_wk=1, bo_up=0.03, bd=None, bd_wk=None, bd_up=None),
        dict(ticker="C", name="MSCI Japan", group="Regions", bo=None, bo_wk=None, bo_up=None, bd="A+B", bd_wk=0, bd_up=-0.05),
        dict(ticker="D", name="Nothing", group="Regions", bo=None, bo_wk=None, bo_up=None, bd=None, bd_wk=None, bd_up=None),
    ])


def test_breakout_rows_order_and_sides():
    rows = breakout_rows(_df())
    assert [(r.ticker, p, up) for r, p, up in rows] == [("B", "bo", True), ("A", "bo", True), ("C", "bd", False)]


def test_where_labels():
    d = _df()
    assert _where(next(d.iloc[[1]].itertuples())) == "Style & size ratio"
    assert _where(next(d.iloc[[2]].itertuples())) == "Region (vs MSCI ACWI)"

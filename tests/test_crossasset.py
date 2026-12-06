"""Cross-Asset Technicals: series list, ratio definitions and Bloomberg template."""
from datetime import date

import pandas as pd
from openpyxl import load_workbook

from syztech.crossasset import load_ratios, load_universe, legs, build_template
from syztech.io.bloomberg_prices import load_prices


def test_every_ratio_leg_is_in_the_series_list():
    ids = set(load_universe().ticker)
    for r in load_ratios().itertuples():
        for t in legs(r.numerator) + legs(r.denominator):
            assert t in ids, f"{r.id}: {t} not in universe.csv"


def test_rows_without_a_ticker_are_flagged():
    u = load_universe()
    assert u[u.bbg_ticker.isna()].check.notna().all()


def test_template_field_series_round_trip(tmp_path):
    out = build_template(tmp_path / "t.xlsx", date(2005, 1, 1), date(2026, 12, 4))
    wb = load_workbook(out)
    ws = wb["BR_SPX_200D"]
    assert ws["D1"].value == "BR_SPX_200D" and ws["F1"].value == "SPX Index"
    assert ws["H1"].value == "PCT_MEMB_PX_GT_200D_MOV_AVG"
    assert ws["A2"].value.startswith("=BDH($F$1,$H$1,Settings!$B$2,Settings!$B$3")
    assert '"Per=W"' in wb["SE_NAAIM"]["A2"].value and '"Per=M"' in wb["CHF_REER"]["A2"].value
    for i, d in enumerate(pd.bdate_range("2026-12-01", periods=3), start=2):   # Bloomberg fills values
        ws.cell(i, 1, d.to_pydatetime()); ws.cell(i, 2, 60.0 + i)
    wb.save(out)
    assert load_prices(tmp_path).series("BR_SPX_200D").tolist() == [62.0, 63.0, 64.0]


def test_single_workbook_has_input_sheets_and_they_are_not_read_as_prices(tmp_path):
    out = build_template(tmp_path / "t.xlsx", date(2004, 7, 1), date(2026, 12, 4))
    wb = load_workbook(out)
    assert wb.sheetnames[:5] == ["Instructions", "Settings", "Analyst view", "Levels", "Questions"]
    assert {"NYAADV Index", "NYSE_UPVOL", "SE_JPM"} <= set(wb.sheetnames)
    wb["Levels"]["D2"] = 5000.0
    wb.save(out)
    res = load_prices(tmp_path)
    assert not {"Analyst view", "Levels", "Questions"} & set(res.reports)


def test_instruction_links_point_to_their_own_sheet(tmp_path):
    ws = load_workbook(build_template(tmp_path / "t.xlsx", date(2004, 7, 1), date(2026, 12, 4)))["Instructions"]
    linked = [(c.value, c.hyperlink.target, c.hyperlink.ref, c.coordinate)
              for row in ws.iter_rows(max_col=1) for c in row if c.hyperlink]
    assert len(linked) == 178
    assert all(t == f"#'{v}'!A1" and ref == coord for v, t, ref, coord in linked)


def test_sentiment_bands_are_mean_plus_minus_one_sd_over_52_weeks():
    from syztech.crossasset import sentiment_bands
    s = pd.Series(range(60), index=pd.date_range("2025-01-03", periods=60, freq="W-FRI"), dtype=float)
    b = sentiment_bands(s)
    assert b.upper.iloc[:51].isna().all()
    last = s.iloc[-52:]
    assert abs(b["mean"].iloc[-1] - last.mean()) < 1e-12
    assert abs(b.upper.iloc[-1] - (last.mean() + last.std())) < 1e-12
    assert abs(b.lower.iloc[-1] - (last.mean() - last.std())) < 1e-12

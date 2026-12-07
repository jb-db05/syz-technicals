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
    assert wb.sheetnames[:5] == ["Instructions", "Settings", "Analyst view", "Levels", "Lowry's"]
    assert {"NYAADV Index", "SE_JPM"} <= set(wb.sheetnames) and "NYSE_UPVOL" not in wb.sheetnames
    wb["Levels"]["D2"] = 5000.0
    wb.save(out)
    res = load_prices(tmp_path)
    assert not {"Analyst view", "Levels", "Lowry's"} & set(res.reports)


def test_instruction_links_point_to_their_own_sheet(tmp_path):
    ws = load_workbook(build_template(tmp_path / "t.xlsx", date(2004, 7, 1), date(2026, 12, 4)))["Instructions"]
    linked = [(c.value, c.hyperlink.target, c.hyperlink.ref, c.coordinate)
              for row in ws.iter_rows(max_col=1) for c in row if c.hyperlink]
    from syztech.crossasset import FROM_LOWRY
    assert len(linked) == len(set(load_universe().ticker) - set(FROM_LOWRY))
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


# ---------------------------------------------------------------- incremental history
def _export(path, data: dict, start="2004-07-01"):
    """A filled export: Settings (requested start) and one sheet per id, Date / Value, as Bloomberg leaves it."""
    with pd.ExcelWriter(path) as xw:
        pd.DataFrame([["Parameter", "Value"], ["Start date", pd.Timestamp(start)]]).to_excel(
            xw, sheet_name="Settings", header=False, index=False)
        for sid, s in data.items():
            pd.DataFrame({"Date": s.index, "Value": s.to_numpy()}).to_excel(xw, sheet_name=sid, index=False)
    return path


def _s(start, n, base=100.0):
    idx = pd.bdate_range(start, periods=n)
    return pd.Series(base + pd.RangeIndex(n).to_numpy(dtype=float), index=idx)


def test_history_parts_split_the_series_list(tmp_path):
    a = load_workbook(build_template(tmp_path / "1.xlsx", date(2004, 7, 1), date(2026, 12, 4), part="1")).sheetnames
    b = load_workbook(build_template(tmp_path / "2.xlsx", date(2004, 7, 1), date(2026, 12, 4), part="2")).sheetnames
    from syztech.crossasset import FROM_LOWRY
    ids = set(load_universe().ticker) - set(FROM_LOWRY)
    sa, sb = set(a) - {"Instructions", "Settings"}, set(b) - {"Instructions", "Settings"}
    assert sa | sb == ids and not sa & sb
    assert "SPX Index" in sa and "XAU Curncy" in sb and "Analyst view" not in a


def test_weekly_export_is_appended_and_overlap_checked(tmp_path):
    from syztech.crossasset.history import update, series
    arch = tmp_path / "h.csv"
    full = _s("2004-07-01", 300)
    update(_export(tmp_path / "p1.xlsx", {"SPX Index": full}), arch)
    wk = _s("2004-07-01", 320).iloc[250:]             # 70 days: 50 overlap, 20 new
    out, rep = update(_export(tmp_path / "w.xlsx", {"SPX Index": wk}, start=wk.index[0]), arch)
    assert rep.appended == {"SPX Index": 20} and not rep.revised and not rep.refused
    assert series(out, "SPX Index").tolist() == _s("2004-07-01", 320).tolist()
    assert list((tmp_path / "backup").glob("history_*.csv"))


def test_revision_is_flagged_and_archive_kept_unless_accepted(tmp_path):
    from syztech.crossasset.history import update, series
    arch = tmp_path / "h.csv"
    update(_export(tmp_path / "p.xlsx", {"SPX Index": _s("2004-07-01", 100)}), arch)
    wk = _s("2004-07-01", 110).iloc[80:].copy()
    wk.iloc[5] += 1.5                                  # Bloomberg revised one close
    out, rep = update(_export(tmp_path / "w.xlsx", {"SPX Index": wk}), arch)
    d = wk.index[5]
    assert len(rep.revised["SPX Index"]) == 1 and series(out, "SPX Index")[d] == wk[d] - 1.5
    out, rep = update(_export(tmp_path / "w.xlsx", {"SPX Index": wk}), arch, accept_revisions=True)
    assert series(out, "SPX Index")[d] == wk[d]


def test_no_overlap_and_short_new_series_are_refused(tmp_path):
    from syztech.crossasset.history import update, read_archive
    arch = tmp_path / "h.csv"
    update(_export(tmp_path / "p.xlsx", {"SPX Index": _s("2004-07-01", 100)}), arch)
    late = _s("2005-06-01", 10)
    _, rep = update(_export(tmp_path / "w.xlsx", {"SPX Index": late, "XAU Curncy": late}, start="2005-06-01"), arch)
    assert "no overlap" in rep.refused["SPX Index"] and "full history first" in rep.refused["XAU Curncy"]
    assert read_archive(arch).id.unique().tolist() == ["SPX Index"] and len(read_archive(arch)) == 100


def test_series_starting_late_is_accepted_from_a_full_history_workbook(tmp_path):
    from syztech.crossasset.history import update
    _, rep = update(_export(tmp_path / "p2.xlsx", {"XBTUSD Curncy": _s("2010-07-19", 50)}), tmp_path / "h.csv")
    assert rep.created == {"XBTUSD Curncy": 50} and not rep.refused


def test_lowry_sheet_becomes_the_two_volume_series(tmp_path):
    from syztech.crossasset.history import lowry_export, update, series
    d = pd.bdate_range("2004-07-16", periods=5)
    src = tmp_path / "deck.xlsx"
    pd.DataFrame({"Date": list(d) + [pd.Timestamp("2004-07-23")], "SPX Index - Last Price": [1.0] * 6,
                  "NYAADV Index - Last Price": [900] * 6, "NYADCL Index - Last Price": [800] * 6,
                  "NYA Index - Advance Volumes": [5e8, 6e8, 7e8, 8e8, 9e8, None],
                  "NYA Index - Decline Volumes": [4e8] * 5 + [None]}).to_excel(src, sheet_name="Lowry's", index=False)
    out, rep = update(lowry_export(src, tmp_path / "v.xlsx", full_history=True), tmp_path / "h.csv")
    assert rep.created == {"NYSE_UPVOL": 5, "NYSE_DNVOL": 5}
    assert series(out, "NYSE_UPVOL").tolist() == [5e8, 6e8, 7e8, 8e8, 9e8]


def test_breadth_engine_needs_every_input():
    from syztech.crossasset.breadth import frame
    arch = pd.DataFrame({"date": pd.bdate_range("2026-01-05", periods=3), "id": "SPX Index", "value": 1.0})
    import pytest
    with pytest.raises(ValueError, match="insufficient_data: NYAADV Index"):
        frame(arch)


def test_thrust_days_thresholds():
    from syztech.crossasset.breadth import thrust_days
    d = pd.DataFrame({"date": pd.bdate_range("2026-01-05", periods=4), "upvol": [90.0, 80.0, 10.0, 50.0],
                      "dnvol": [10.0, 20.0, 90.0, 50.0]})
    t = thrust_days(d)
    assert t.up90.tolist() == [True, False, False, False] and t.up80.tolist() == [True, True, False, False]
    assert t.down90.tolist() == [False, False, True, False]


def test_weekly_workbook_keeps_archive_series_and_sets_its_dates(tmp_path):
    wb = load_workbook(build_template(tmp_path / "w.xlsx", date(2026, 9, 4), date(2026, 12, 4),
                                      only={"SPX Index", "XAU Curncy"}, rolling=True))
    assert [n for n in wb.sheetnames if n in ("SPX Index", "XAU Curncy", "SE_JPM")] == ["SPX Index", "XAU Curncy"]
    assert wb["Settings"]["B3"].value == "=WORKDAY(TODAY(),-1)" and wb["Settings"]["B2"].value == "=EDATE(B3,-3)"


def test_lowry_sheet_in_the_weekly_workbook_is_appended(tmp_path):
    from syztech.crossasset.history import update
    arch = tmp_path / "h.csv"
    d = pd.bdate_range("2004-07-16", periods=8)
    first = _export(tmp_path / "p.xlsx", {"NYSE_UPVOL": pd.Series([1e8] * 6, index=d[:6]),
                                          "NYSE_DNVOL": pd.Series([2e8] * 6, index=d[:6])})
    update(first, arch)
    wk = tmp_path / "weekly.xlsx"
    with pd.ExcelWriter(wk) as xw:
        pd.DataFrame([["Parameter", "Value"], ["Start date", d[3]]]).to_excel(xw, sheet_name="Settings", header=False, index=False)
        pd.DataFrame({"Date": d[3:], "SPX Index - Last Price": 1.0, "NYAADV Index - Last Price": 900,
                      "NYADCL Index - Last Price": 800, "NYA Index - Advance Volumes": 1e8,
                      "NYA Index - Decline Volumes": 2e8}).to_excel(xw, sheet_name="Lowry's", index=False)
    _, rep = update(wk, arch)
    assert rep.appended == {"NYSE_UPVOL": 2, "NYSE_DNVOL": 2} and not rep.refused


def test_weekly_workbook_carries_new_series_with_their_own_start(tmp_path):
    wb = load_workbook(build_template(tmp_path / "w.xlsx", date(2026, 9, 4), date(2026, 12, 4),
                                      only={"SPX Index"}, new={"M7JP Index"}, rolling=True))
    ws = wb["M7JP Index"]
    assert ws["I1"].value == "Start" and ws["J1"].value.date() == date(2004, 7, 1)
    assert ws["A2"].value.startswith("=BDH($F$1,$H$1,$J$1,Settings!$B$3")
    assert wb["SPX Index"]["A2"].value.startswith("=BDH($F$1,$H$1,Settings!$B$2,")
    assert wb.sheetnames[-1] == "M7JP Index"                     # new series at the end


def test_new_series_accepted_from_a_short_workbook_when_its_sheet_asks_for_full_history(tmp_path):
    from syztech.crossasset.history import update
    p = tmp_path / "weekly.xlsx"
    s = _s("2004-07-01", 30)
    with pd.ExcelWriter(p) as xw:
        pd.DataFrame([["Parameter", "Value"], ["Start date", pd.Timestamp("2026-09-04")]]).to_excel(
            xw, sheet_name="Settings", header=False, index=False)
        df = pd.DataFrame({"Date": s.index, "Value": s.to_numpy()})
        df.to_excel(xw, sheet_name="M7JP Index", index=False)
        df.to_excel(xw, sheet_name="XAU Curncy", index=False)
    from openpyxl import load_workbook as lw
    wb = lw(p); wb["M7JP Index"]["I1"], wb["M7JP Index"]["J1"] = "Start", pd.Timestamp("2004-07-01").to_pydatetime(); wb.save(p)
    _, rep = update(p, tmp_path / "h.csv")
    assert rep.created == {"M7JP Index": 30} and "full history first" in rep.refused["XAU Curncy"]

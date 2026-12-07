"""Bloomberg price-export template: one sheet per ticker with a BDH formula (BUILD_SPEC §2.1, shape 2).

Each sheet shows its own dates, so instruments with shorter histories or other holiday
calendars can never be misaligned. Start / end dates live once, on the Settings sheet.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

NAVY, ORANGE, FONT = "202945", "FF6C0E", "Nunito Sans"
BDH_OPTIONS = ['"Days=W"', '"Fill=B"', '"Dates=S"', '"CshAdjNormal=Y"', '"CshAdjAbnormal=Y"', '"CapChg=Y"']
INVALID_SHEET_CHARS = set('[]:*?/\\')


def sheet_name(ticker: str) -> str:
    """Excel forbids / * ? : [ ] \\ in tab names (BRK/A US Equity, BP/ LN Equity): they become "_" in the tab name only.
    The ticker itself stays in cell D1, which is what the formula pulls and what the reader loads."""
    return "".join("_" if c in INVALID_SHEET_CHARS else c for c in ticker)


def bdh_formula(currency: str | None = None, price_return: bool = False, weekly: bool = False,
                ticker_ref: str = "$D$1", field: str = '"PX_LAST"', per: str | None = None,
                start_ref: str = "Settings!$B$2") -> str:
    """Daily PX_LAST; `currency` (e.g. "USD") converts the series in Bloomberg, otherwise the local currency.
    `price_return`: ordinary cash dividends are not added back (CshAdjNormal=N) – to compare with a price index;
    splits, spin-offs and special dividends stay adjusted."""
    base = [o.replace("CshAdjNormal=Y", "CshAdjNormal=N") for o in BDH_OPTIONS] if price_return else BDH_OPTIONS
    per = per or ("W" if weekly else None)
    opts = base + ([f'"Per={per}"'] if per else []) + ([f'"Currency={currency}"'] if currency else [])   # Per=W / M: one value a week / month
    return f'=BDH({ticker_ref},{field},{start_ref},Settings!$B$3,{",".join(opts)})'


def _text(v) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def build_template(universe: pd.DataFrame, out: str | Path, start: date, end: date, reference: bool = False,
                   intro: tuple[str, ...] = ()) -> Path:
    head_font = Font(name=FONT, bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=NAVY)
    body_font = Font(name=FONT, color=NAVY)
    wb = Workbook()

    ins = wb.active
    ins.title = "Instructions"
    lines = [
        ("Syz Research – Bloomberg price export for syz-technicals", True),
        *[(t, True) for t in intro],
        ("", False),
        ("1. Open in Excel on a Bloomberg terminal. Each ticker sheet fills from cell A2 (dates in A, PX_LAST in B).", False),
        ("2. Adjust the start / end dates on the Settings sheet if needed (end = last completed trading day).", False),
        ("3. Wait until every sheet has finished loading (no '#N/A Requesting Data...').", False),
        ("4. Save as .xlsx and attach it to the Claude session. No paste-as-values needed – saved values are read.", False),
        ("Do not rename sheets: the sheet name is the series id (the Bloomberg ticker and field sit in F1 / H1). "
         "Do not add derived columns (MAs etc.)." if "bbg_ticker" in universe.columns else
         "Do not rename sheets: the sheet name is the ticker. Do not add derived columns (MAs etc.).", False),
        ("Holidays are left blank (Fill=B) on purpose – never use 'previous value' fill.", False),
        ("", False),
        ("Ticker", True), ]
    for i, (txt, bold) in enumerate(lines, start=1):
        c = ins.cell(i, 1, txt)
        c.font = Font(name=FONT, bold=bold, color=NAVY, size=14 if i == 1 else 11)
    r0 = len(lines)
    extra = [c for c in ("bbg_ticker", "field", "check") if c in universe.columns]
    labels = {"bbg_ticker": "Bloomberg ticker", "field": "Field", "check": "To check"}
    for j, h in enumerate(["Ticker", "Name", "Asset class", "Group"] + [labels[c] for c in extra], start=1):
        c = ins.cell(r0, j, h)
        c.font, c.fill = head_font, head_fill
    for k, u in enumerate(universe.itertuples(index=False), start=r0 + 1):
        ins.cell(k, 1, u.ticker).hyperlink = f"#'{sheet_name(str(u.ticker))}'!A1"
        ins.cell(k, 1).font = Font(name=FONT, color=ORANGE, underline="single")
        for j, v in enumerate([u.name, u.asset_class, u.group] + [getattr(u, c) for c in extra], start=2):
            ins.cell(k, j, None if pd.isna(v) else v).font = body_font
        if "check" in extra and _text(getattr(u, "check")):
            ins.cell(k, 4 + len(extra)).font = Font(name=FONT, bold=True, color=ORANGE)
    for col, w in zip("ABCDEFG", (22, 62, 14, 24, 30, 32, 60)):
        ins.column_dimensions[col].width = w

    st = wb.create_sheet("Settings")
    st["A1"], st["B1"] = "Parameter", "Value"
    st["A2"], st["B2"] = "Start date", start
    st["A3"], st["B3"] = "End date", end
    for c in ("A1", "B1"):
        st[c].font, st[c].fill = head_font, head_fill
    for c in ("B2", "B3"):
        st[c].number_format = "yyyy-mm-dd"
        st[c].font = Font(name=FONT, bold=True, color=ORANGE)
    st["A2"].font = st["A3"].font = body_font
    st.column_dimensions["A"].width, st.column_dimensions["B"].width = 14, 14

    for u in universe.itertuples(index=False):
        t = str(u.ticker)
        tab = sheet_name(t)
        if len(tab) > 31:
            raise ValueError(f"{t}: cannot be used as an Excel sheet name")
        ws = wb.create_sheet(tab)
        cur = getattr(u, "currency", None)
        pr = str(getattr(u, "price_return", "")).strip().upper() in ("Y", "YES", "TRUE", "1")
        per = str(getattr(u, "periodicity", "") or "").strip().upper()
        per = per if per in ("W", "M") else None
        src, fld = _text(getattr(u, "bbg_ticker", None)), _text(getattr(u, "field", None))
        if src is not None or fld is not None or "bbg_ticker" in universe.columns:
            # series keyed on its own id (D1 = tab); the Bloomberg ticker and field sit in F1 / H1 and can be typed in
            head = (("A1", "Date"), ("B1", "Value"), ("C1", "Ticker"), ("D1", t), ("E1", "Bloomberg ticker"),
                    ("F1", src or ""), ("G1", "Field"), ("H1", fld or "PX_LAST"))
            for ref, v in head:
                ws[ref] = v
                ws[ref].font, ws[ref].fill = head_font, head_fill
            for ref in ("F1", "H1"):
                ws[ref].fill = PatternFill("solid", fgColor=ORANGE)
            ws.column_dimensions["F"].width, ws.column_dimensions["H"].width = 30, 32
            own = getattr(u, "start", None)
            own = None if own is None or (not isinstance(own, (date, pd.Timestamp)) and pd.isna(own)) else own
            if own is not None:                     # full history for a series not yet in the archive
                ws["I1"], ws["J1"] = "Start", pd.Timestamp(own).to_pydatetime()
                ws["I1"].font, ws["I1"].fill = head_font, head_fill
                ws["J1"].number_format = "yyyy-mm-dd"
            ws["A2"] = bdh_formula(cur if isinstance(cur, str) and cur.strip() else None, price_return=pr, per=per,
                                   ticker_ref="$F$1", field="$H$1", start_ref="$J$1" if own is not None else "Settings!$B$2")
        else:
            for ref, v in (("A1", "Date"), ("B1", "PX_LAST"), ("C1", "Ticker"), ("D1", t)):
                ws[ref] = v
                ws[ref].font, ws[ref].fill = head_font, head_fill
            ws["D1"].fill = PatternFill("solid", fgColor=ORANGE)
            ws["A2"] = bdh_formula(cur if isinstance(cur, str) and cur.strip() else None, price_return=pr, per=per)
        ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 12, 14
        ws.column_dimensions["D"].width = 20
        ws.freeze_panes = "A2"
        ws.sheet_view.zoomScale = 100
        ws["A2"].alignment = Alignment(horizontal="left")
    if reference:
        # one row per ticker: name, GICS sub-industry and GICS sector from Bloomberg (display only, for grouping)
        rf = wb.create_sheet("Reference", 2)
        for j, h in enumerate(["Ticker", "Name", "GICS sub-industry", "GICS sector"], start=1):
            c = rf.cell(1, j, h)
            c.font, c.fill = head_font, head_fill
        for k, tk in enumerate(universe.ticker, start=2):
            rf.cell(k, 1, tk).font = body_font
            rf.cell(k, 2, f'=BDP($A{k},"NAME")')
            rf.cell(k, 3, f'=BDP($A{k},"GICS_SUB_INDUSTRY_NAME")')
            rf.cell(k, 4, f'=BDP($A{k},"GICS_SECTOR_NAME")')
        for col, w in zip("ABCD", (20, 40, 44, 28)):
            rf.column_dimensions[col].width = w
        rf.freeze_panes = "A2"
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out

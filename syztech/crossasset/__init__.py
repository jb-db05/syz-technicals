"""Cross-Asset Technicals – the CIO-office top layer (started 6 Dec 2026).

`universe.csv` lists every series the page reads (id, Bloomberg ticker, field, section, group);
rows flagged in `check` carry a ticker or field still to be confirmed on the terminal.
`ratios.csv` defines the cross-asset ratios and curve spreads, computed from those series.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
FROM_LOWRY = ("NYSE_UPVOL", "NYSE_DNVOL")   # loaded from Florian's Lowry's sheet, never requested through the template
SECTIONS = ["Equities", "Rates", "Credit", "FX", "Commodities", "Crypto", "Volatility", "Breadth", "Sentiment"]


def load_universe(path: str | Path = HERE / "universe.csv") -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False).replace("", pd.NA)
    df["decimals"] = pd.to_numeric(df["decimals"]).astype("Int64")
    bad = sorted(set(df.asset_class) - set(SECTIONS))
    if bad:
        raise ValueError(f"unknown section(s): {bad}")
    if df.ticker.duplicated().any():
        raise ValueError(f"duplicate ids: {list(df.ticker[df.ticker.duplicated()])}")
    return df


def load_ratios(path: str | Path = HERE / "ratios.csv") -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False).replace("", pd.NA)


BAND_WEEKS = 52   # sentiment bands: mean ± 1 standard deviation over 52 weeks (Florian, 6 Dec 2026)


def sentiment_bands(weekly: pd.Series, weeks: int = BAND_WEEKS) -> pd.DataFrame:
    """Weekly sentiment reading → value, mean, upper and lower band (mean ± 1 sample standard deviation of the
    last `weeks` readings, the current one included). No band until `weeks` readings exist – nothing is filled."""
    s = weekly.dropna().sort_index()
    m, sd = s.rolling(weeks).mean(), s.rolling(weeks).std()
    return pd.DataFrame({"value": s, "mean": m, "upper": m + sd, "lower": m - sd})


def legs(expr) -> list[str]:
    """'A+B+C' → ['A', 'B', 'C'] (an equal-weight basket); empty → []."""
    return [] if pd.isna(expr) else [x.strip() for x in str(expr).split("+") if x.strip()]


QUESTIONS = [
    ("Rows flagged 'To check'", "Type the Bloomberg ticker in F1 (and the field in H1) of each flagged sheet, or delete the sheet "
     "to drop the series. A series without a ticker is left out of the page, never filled."),
]


LOWRY_HEADER = ["Date", "SPX Index - Last Price", "NYAADV Index - Last Price", "NYADCL Index - Last Price",
                "NYA Index - Advance Volumes", "NYA Index - Decline Volumes"]


def build_template(out: str | Path, start, end, part: str = "weekly", only: set[str] | None = None,
                   rolling: bool = False, new: set[str] | None = None) -> Path:
    """part 'weekly': the series in `only` (those with history in the archive) plus the analyst view, drawn levels,
    the Lowry's sheet and open questions; `rolling` sets the dates by formula (end = last weekday, start = 3 months before).
    part '1' / '2': history download – part 1 equities, rates and credit; part 2 everything else.
    part 'catchup': full history of the series in `only` (those still missing from the archive)."""
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from ..io.template import build_template as _bt, FONT, NAVY, ORANGE
    from .history import PART1
    uni = load_universe()
    uni = uni[~uni.ticker.isin(FROM_LOWRY)].reset_index(drop=True)
    new = set(new or ()) if part == "weekly" else set()
    if only is not None:
        uni = uni[uni.ticker.isin(set(only) | new)].reset_index(drop=True)
    if new:      # series not yet in the archive ride along with their full history (own start date on their sheet)
        from .history import HISTORY_START
        uni = pd.concat([uni[~uni.ticker.isin(new)], uni[uni.ticker.isin(new)]], ignore_index=True)
        uni["start"] = [HISTORY_START if t in new else None for t in uni.ticker]
    if part == "catchup":
        return _bt(uni, out, start, end, intro=(
            "Catch-up download – full history of the series not yet in the archive. Run once.",
            "Type the Bloomberg ticker in F1 (and the field in H1) where it is empty or rejected; delete a sheet to drop "
            "that series. A series left without data is simply not on the page."))
    if part in ("1", "2"):
        uni = uni[uni.asset_class.isin(PART1) == (part == "1")].reset_index(drop=True)
        return _bt(uni, out, start, end, intro=(
            f"Full-history download, part {part} of 2 ({'equities, rates, credit' if part == '1' else 'FX, commodities, crypto, volatility, breadth, sentiment'}) – run once.",
            "Run part 1 and part 2 on different days if the data limit is a concern. Fill the flagged sheets first."))
    path = _bt(uni, out, start, end, intro=(
        "Weekly input file for the Cross-Asset Technicals page – open on the terminal, let every sheet load, save, send.",
        "Dates set themselves (Settings: end = last weekday, start = three months before). Type by hand only in the "
        "orange cells of 'Analyst view' and 'Levels'; paste the Lowry's sheet values into 'Lowry's'.",
        *(["Series not yet in the history are at the end, with their own start date (1 Jul 2004, cell J1): they load "
           "their full history once. Those flagged 'To check' still need a ticker in F1 – leave them empty if unknown."]
          if new else [])))
    wb = load_workbook(path)
    if rolling:
        st = wb["Settings"]
        st["B3"] = "=WORKDAY(TODAY(),-1)"
        st["B2"] = "=EDATE(B3,-3)"
        st["C2"], st["C3"] = "three months before the end date", "last weekday – overwrite with a date if needed"
    head = dict(font=Font(name=FONT, bold=True, color="FFFFFF"), fill=PatternFill("solid", fgColor=NAVY))
    body, inp = Font(name=FONT, color=NAVY), PatternFill("solid", fgColor="FFF1E6")

    def header(ws, cols, widths):
        for j, (h, w) in enumerate(zip(cols, widths), start=1):
            c = ws.cell(1, j, h); c.font, c.fill = head["font"], head["fill"]
            ws.column_dimensions[chr(64 + j)].width = w
        ws.freeze_panes = "A2"

    av = wb.create_sheet("Analyst view", 2)
    header(av, ["Item", "Text"], [34, 120])
    rows = [("Edition date", None), ("View – line 1", None), ("View – line 2", None), ("View – line 3", None),
            ("Half sessions this week (dates)", None), ("Notes for this edition", None)]
    for i, (k, v) in enumerate(rows, start=2):
        av.cell(i, 1, k).font = Font(name=FONT, bold=True, color=NAVY)
        c = av.cell(i, 2, v); c.fill, c.font, c.alignment = inp, body, Alignment(wrap_text=True, vertical="top")

    lv = wb.create_sheet("Levels", 3)
    header(lv, ["Id", "Name", "Section", "Support", "Resistance", "Levels as of", "Comment"], [30, 46, 14, 12, 12, 14, 40])
    priced = uni[uni.asset_class.isin(["Equities", "Rates", "Credit", "FX", "Commodities", "Crypto", "Volatility"])]
    for i, u in enumerate(priced.itertuples(index=False), start=2):
        for j, v in enumerate([u.ticker, u.name, u.asset_class], start=1):
            lv.cell(i, j, v).font = body
        for j in range(4, 8):
            lv.cell(i, j).fill = inp
        lv.cell(i, 6).number_format = "yyyy-mm-dd"

    lw = wb.create_sheet("Lowry's", 4)
    header(lw, LOWRY_HEADER, [12, 22, 24, 24, 26, 26])
    lw.freeze_panes = "A2"
    note = lw.cell(1, 8, "Paste here the values of the Lowry's sheet (same six columns, any date order) – at least the "
                         "last three months. NYSE advancing / declining volume come only from this sheet.")
    note.font = Font(name=FONT, bold=True, color=ORANGE)
    lw.column_dimensions["H"].width = 90
    wb.save(path)
    return path

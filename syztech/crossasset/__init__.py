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


def build_template(out: str | Path, start, end, part: str = "weekly") -> Path:
    """part 'weekly': every series plus the analyst view, drawn levels and open questions (start three months back).
    part '1' / '2': history download only – part 1 equities, rates and credit; part 2 everything else."""
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from ..io.template import build_template as _bt, FONT, NAVY, ORANGE
    from .history import PART1
    uni = load_universe()
    uni = uni[~uni.ticker.isin(FROM_LOWRY)].reset_index(drop=True)
    if part in ("1", "2"):
        uni = uni[uni.asset_class.isin(PART1) == (part == "1")].reset_index(drop=True)
        return _bt(uni, out, start, end, intro=(
            f"Full-history download, part {part} of 2 ({'equities, rates, credit' if part == '1' else 'FX, commodities, crypto, volatility, breadth, sentiment'}) – run once.",
            "Run part 1 and part 2 on different days if the data limit is a concern. Fill the flagged sheets first."))
    path = _bt(uni, out, start, end, intro=(
        "Single input file for the Cross-Asset Technicals page – Bloomberg series, analyst view, drawn levels, open questions.",
        "Type by hand only in the orange cells of 'Analyst view', 'Levels' and 'Questions', and in F1 / H1 of the flagged sheets."))
    wb = load_workbook(path)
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

    qs = wb.create_sheet("Questions", 4)
    header(qs, ["Question", "Detail", "Answer"], [36, 100, 50])
    for i, (q, d) in enumerate(QUESTIONS, start=2):
        qs.cell(i, 1, q).font = Font(name=FONT, bold=True, color=NAVY)
        qs.cell(i, 2, d).font, qs.cell(i, 2).alignment = body, Alignment(wrap_text=True, vertical="top")
        qs.cell(i, 3).fill = inp
    wb.save(path)
    return path

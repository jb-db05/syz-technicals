"""Sectors & style across four regions (US, Europe, Japan, Emerging Markets): technical review.

Cover · key readings · regions against the MSCI ACWI · global sector heatmap · style & size ratios ·
one section per region (dashboard, rotation map, industries for the US and Europe) · method ·
every chart · legal disclaimer. Facts and the rule that fired only – no interpretation prose.

Style and size are read as ratios (e.g. S&P 500 Growth ÷ Value, rebased to 100): the trend engine is applied
to the ratio itself, so a Bullish ratio means the numerator leads by the same rules as any price.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

from ..charts.syz_style import FONT, register_fonts
from ..fmt import EN_DASH, num
from ..indicators.ma import sma
from ..indicators.rs import relative_strength
from ..io.bloomberg_prices import SeriesReport
from .listdoc import V_ORDER
from .sectordoc import REL_ORDER, _p, _posneg, _rel, _relstyle, _vstyle, _vtxt
from .weekly import (AMBER, BLUEB, GREY, L_COVER, L_DISCLAIMER, L_FINAL, MINT, MULB, NAVY, ORANGE, SKY, VGLYPH, VLABEL, W, X0,
                     Deck, box, chart_image, full_page_chart, rgb, source, table, text, verdict_style)

SECTOR_KEYS = [("EN", "Energy"), ("MT", "Materials"), ("IN", "Industrials"), ("CD", "Consumer Discretionary"),
               ("CS", "Consumer Staples"), ("HC", "Health Care"), ("FN", "Financials"), ("IT", "Information Technology"),
               ("TC", "Communication Services"), ("UT", "Utilities"), ("RE", "Real Estate")]
S5_KEYS = {"S5ENRS": "EN", "S5MATR": "MT", "S5INDU": "IN", "S5COND": "CD", "S5CONS": "CS", "S5HLTH": "HC", "S5FINL": "FN",
           "S5INFT": "IT", "S5TELS": "TC", "S5UTIL": "UT", "S5RLST": "RE"}
# (region, benchmark ticker, benchmark display name, sector group, industry group or None, style group)
REGIONS = [("US", "SPX Index", "S&P 500", "US – Sectors", "US – Industry groups", "US – Style & size"),
           ("Europe", "MXEU Index", "MSCI Europe", "Europe – Sectors (MSCI)", "Europe – Stoxx 600 supersectors", "Europe – Style & size"),
           ("Japan", "MXJP Index", "MSCI Japan", "Japan – Sectors (MSCI)", None, "Japan – Style & size"),
           ("EM", "MXEF Index", "MSCI EM", "EM – Sectors (MSCI)", None, "EM – Style & size")]
REGION_NAME = {"US": "United States", "Europe": "Europe", "Japan": "Japan", "EM": "Emerging markets"}
# style & size ratios: (region, numerator, denominator, display name, numerator label, denominator label)
RATIOS = [("US", "SGX Index", "SVX Index", "US Growth ÷ Value", "Growth", "Value"),
          ("US", "RTY Index", "SPX Index", "US Small ÷ Large caps", "Small caps", "Large caps"),
          ("US", "MID Index", "SPX Index", "US Mid ÷ Large caps", "Mid caps", "Large caps"),
          ("US", "SPW Index", "SPX Index", "US Equal ÷ Cap weight", "Equal weight", "Cap weight"),
          ("US", "NDX Index", "SPX Index", "Nasdaq 100 ÷ S&P 500", "Nasdaq 100", "S&P 500"),
          ("US", "QUAL US Equity", "SPX Index", "US Quality ÷ S&P 500", "Quality", "S&P 500"),
          ("US", "MTUM US Equity", "SPX Index", "US Momentum ÷ S&P 500", "Momentum", "S&P 500"),
          ("US", "USMV US Equity", "SPX Index", "US Min Vol ÷ S&P 500", "Min Vol", "S&P 500"),
          ("Europe", "MXEU000G Index", "MXEU000V Index", "Europe Growth ÷ Value", "Growth", "Value"),
          ("Europe", "SCXP Index", "SXXP Index", "Europe Small ÷ Stoxx 600", "Small caps", "Large caps"),
          ("Europe", "MCXP Index", "SXXP Index", "Europe Mid ÷ Stoxx 600", "Mid caps", "Large caps"),
          ("Japan", "MXJP000G Index", "MXJP000V Index", "Japan Growth ÷ Value", "Growth", "Value"),
          ("Japan", "TPXSM Index", "TPXC30 Index", "Japan Small ÷ Core 30", "Small caps", "Large caps"),
          ("Japan", "NKY Index", "TPX Index", "Nikkei 225 ÷ TOPIX", "Nikkei 225", "TOPIX"),
          ("EM", "MXEF000G Index", "MXEF000V Index", "EM Growth ÷ Value", "Growth", "Value")]
# the style & size map: one row per kind of ratio, one column per region (display name of the ratio -> row)
STYLE_ROWS = [("Growth ÷ Value", ["US Growth ÷ Value", "Europe Growth ÷ Value", "Japan Growth ÷ Value", "EM Growth ÷ Value"]),
              ("Small ÷ Large caps", ["US Small ÷ Large caps", "Europe Small ÷ Stoxx 600", "Japan Small ÷ Core 30"]),
              ("Mid ÷ Large caps", ["US Mid ÷ Large caps", "Europe Mid ÷ Stoxx 600"]),
              ("Equal ÷ Cap weight", ["US Equal ÷ Cap weight"]),
              ("Nasdaq 100 ÷ S&P 500", ["Nasdaq 100 ÷ S&P 500"]),
              ("Quality ÷ S&P 500", ["US Quality ÷ S&P 500"]),
              ("Momentum ÷ S&P 500", ["US Momentum ÷ S&P 500"]),
              ("Min Vol ÷ S&P 500", ["US Min Vol ÷ S&P 500"]),
              ("Nikkei 225 ÷ TOPIX", ["Nikkei 225 ÷ TOPIX"])]
BENCH_NAMES = {"MXWD Index": "MSCI ACWI", "SPX Index": "S&P 500", "MXEU Index": "MSCI Europe", "MXJP Index": "MSCI Japan",
               "MXEF Index": "MSCI EM", "SXXP Index": "Stoxx 600", "TPX Index": "TOPIX"}
MAP_LABELS = {"Capital Goods": "Capital goods", "Commercial & Professional Services": "Comm. & prof. services",
              "Transportation": "Transport", "Automobiles & Components": "Autos", "Consumer Durables & Apparel": "Cons. durables",
              "Consumer Services": "Cons. services", "Consumer Discretionary Distribution & Retail": "Discretionary retail",
              "Consumer Staples Distribution & Retail": "Staples retail", "Food, Beverage & Tobacco": "Food & bev.",
              "Household & Personal Products": "Household prod.", "Health Care Equipment & Services": "HC equip. & serv.",
              "Pharmaceuticals, Biotechnology & Life Sciences": "Pharma & biotech", "Financial Services": "Fin. services",
              "Software & Services": "Software", "Technology Hardware & Equipment": "Tech hardware",
              "Semiconductors & Semiconductor Equipment": "Semis", "Telecommunication Services": "Telecom",
              "Media & Entertainment": "Media & ent.", "Personal Care, Drug & Grocery Stores": "Personal care & grocery",
              "Industrial Goods & Services": "Industrial goods", "Construction & Materials": "Construction",
              "Consumer Discretionary": "Cons. discretionary", "Consumer Staples": "Cons. staples",
              "Information Technology": "IT", "Communication Services": "Comm. services", "Emerging Markets": "EM"}
STALE_DAYS = 10            # a series whose last close is older than this (vs the export's last date) is left out


def ratio_key(num_t: str, den_t: str) -> str:
    return f"{num_t} ÷ {den_t}"


def add_ratio(prices, num_t: str, den_t: str) -> str | None:
    """Append num ÷ den (common dates only, rebased to 100 at the first common date) as a series. None if missing."""
    if num_t not in prices.reports or den_t not in prices.reports:
        return None
    a, b = prices.series(num_t), prices.series(den_t)
    both = pd.concat([a, b], axis=1, join="inner").dropna()
    if both.empty:
        return None
    r = both.iloc[:, 0] / both.iloc[:, 1]
    r = r / r.iloc[0] * 100.0
    key = ratio_key(num_t, den_t)
    add = pd.DataFrame({"date": r.index, "ticker": key, "close": r.to_numpy()})
    prices.prices = pd.concat([prices.prices[prices.prices.ticker != key], add], ignore_index=True)
    prices.reports[key] = SeriesReport(ticker=key, source="ratio of two export series", name=key, raw_rows=len(r),
                                       first=r.index[0], last=r.index[-1], bars=len(r))
    return key


def build_universe(base: pd.DataFrame, prices, asof) -> tuple[pd.DataFrame, list[str]]:
    """Base template universe + 52-week levels + region / sector keys + ratio rows. Stale series are left out."""
    end_all = pd.Timestamp(asof)
    rows, dropped = [], []
    region_of = {}
    for reg, bench, _, sg, ig, styg in REGIONS:
        for g in (sg, ig, styg):
            if g:
                region_of[g] = reg
    for r in base.to_dict("records"):
        t = r["ticker"]
        if t not in prices.reports or prices.reports[t].bars == 0:
            dropped.append(f"{r['name']} ({t}): no prices")
            continue
        s = prices.series(t).dropna()
        if (end_all - s.index[-1]).days > STALE_DAYS:
            dropped.append(f"{r['name'].replace(' (ticker to confirm)', '')} ({t}): last close {s.index[-1].date()}, series discontinued")
            continue
        r = dict(r)
        r["name"] = str(r["name"]).replace(" (ticker to confirm)", "")
        r["region"] = "Global" if r["group"] == "Regions" else region_of.get(r["group"], "")
        code = t.split()[0]
        r["sector_key"] = S5_KEYS.get(code) or (code[5:7] if code.startswith("MX") and len(code) == 7 and code[4] == "0" else None)
        if t == "SPX Index":                     # the S&P 500 also reads against the ACWI (both USD)
            r["benchmark"] = "MXWD Index"
        rows.append(r)
    for reg, n_t, d_t, name, _, _ in RATIOS:
        key = add_ratio(prices, n_t, d_t)
        if key is None:
            dropped.append(f"{name}: a leg has no prices")
            continue
        rows.append(dict(ticker=key, name=name, asset_class="index", group=f"{reg} – Ratios", benchmark=None, decimals=1,
                         region=reg, sector_key=None))
    u = pd.DataFrame(rows)
    for c in ("support", "resistance", "support_origin", "resistance_origin", "levels_asof"):
        u[c] = None
    u = u.astype(object)
    for i, r in u.iterrows():
        s = prices.series(r.ticker).dropna()
        s = s[s.index <= end_all]
        end = s.index[-1]
        w = s[(s.index > end - pd.Timedelta(weeks=52)) & (s.index < end)]
        if float(s.iloc[-1]) < 10:                # e.g. MSCI Japan sectors in USD (about 2.0): two decimals
            u.loc[i, "decimals"] = 2
        u.loc[i, ["support", "resistance", "support_origin", "resistance_origin", "levels_asof"]] = [
            float(w.min()), float(w.max()), f"52w low ({w.idxmin().date()})", f"52w high ({w.idxmax().date()})", str(end.date())]
    return u, dropped


def rotation_points(prices, tickers: list[str], bench: str, tail: int = 20, step: int = 4, smooth: int = 5) -> pd.DataFrame:
    """x = RS vs its 200-day average (%), y = 3-month change in RS (%): today and an anchor every `step` bars back to
    `tail` bars (k = bars back).

    The trail is smoothed, the latest point is not: each past anchor is the average of the raw daily points within
    min(`smooth`, k) bars on either side, so k = 0 is today's actual position (xr, yr keep the raw values). The maps
    join the anchors with a curve. Nothing is filled: only common dates of the two series enter."""
    out = []
    b = prices.series(bench)
    for t in tickers:
        rs = relative_strength(prices.series(t), b)
        if len(rs) < 200 + 63 + tail + smooth + 1:
            continue
        ma = sma(rs, 200)
        x = ((rs / ma - 1) * 100).to_numpy()
        y = ((rs / rs.shift(63) - 1) * 100).to_numpy()
        n = len(rs)
        for k in range(tail, -1, -step):
            i, h = n - 1 - k, min(smooth, k)
            out.append(dict(ticker=t, k=k, x=float(x[i - h:i + h + 1].mean()), y=float(y[i - h:i + h + 1].mean()),
                            xr=float(x[i]), yr=float(y[i])))
    return pd.DataFrame(out)


def _curve(xy: np.ndarray, per: int = 14) -> np.ndarray:
    """Catmull-Rom curve through the anchor points (passes through every anchor, ends exactly on the last)."""
    if len(xy) < 3:
        return xy
    p = np.vstack([xy[0], xy, xy[-1]])
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for t in np.linspace(0, 1, per, endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(xy[-1])
    return np.array(out)


def _place_labels(ax, fig, items, fontsize=7):
    """Greedy label placement: for each head (largest moves first) the first of eight offsets that overlaps no other
    label and no other head; a thin leader line when the label had to move away."""
    fig.canvas.draw()
    to_px = ax.transData.transform
    heads = [to_px((it["x"], it["y"])) for it in items]
    cw, ch = fontsize * 0.58 * fig.dpi / 72, fontsize * 1.25 * fig.dpi / 72
    cand = [(1, 1), (1, -1), (-1, 1), (-1, -1), (0, 1.6), (0, -1.6), (2.2, 0), (-2.2, 0),
            (1.8, 2.2), (-1.8, 2.2), (1.8, -2.2), (-1.8, -2.2)]
    boxes = []
    (x0, y0), (x1, y1) = ax.transData.transform([(ax.get_xlim()[0], ax.get_ylim()[0]), (ax.get_xlim()[1], ax.get_ylim()[1])])
    for n_, it in enumerate(items):
        hx, hy = heads[n_]
        w = cw * len(it["label"])
        best = None
        for dx, dy in cand:
            g = 7 * fig.dpi / 72
            bx = hx + dx * g if dx > 0 else hx + dx * g - w if dx < 0 else hx - w / 2
            by = hy + dy * g * 0.8 - (ch if dy < 0 else 0) + (0 if dy else -ch / 2)
            box = (bx, by, bx + w, by + ch)
            if box[0] < x0 or box[2] > x1 or box[1] < y0 or box[3] > y1:
                continue
            hit = any(not (box[2] < o[0] or box[0] > o[2] or box[3] < o[1] or box[1] > o[3]) for o in boxes)
            hit = hit or any(m != n_ and box[0] - 4 < px < box[2] + 4 and box[1] - 4 < py < box[3] + 4 for m, (px, py) in enumerate(heads))
            if not hit:
                best = (box, (dx, dy)); break
        if best is None:
            g = 7 * fig.dpi / 72
            best = ((hx + g, hy + g * 0.8, hx + g + w, hy + g * 0.8 + ch), (1, 1))
        box, (dx, dy) = best
        boxes.append(box)
        inv = ax.transData.inverted().transform
        tx, ty = inv((box[0], box[1]))
        ax.text(tx, ty, it["label"], fontsize=fontsize, color="#202945", ha="left", va="bottom", zorder=5)
        if abs(dx) > 1.2 or abs(dy) > 1.2:
            lx, ly = inv(((box[0] + box[2]) / 2, box[1] if dy > 0 else box[3]))
            ax.plot([it["x"], lx], [it["y"], ly], color="#B8BFCC", lw=0.5, zorder=2.5)


def rotation_map(pts: pd.DataFrame, labels: dict, verdicts: dict, out: Path, bench_name: str, size=(10.28, 4.95)) -> Path:
    """Rotation map: relative trend (x) against relative momentum (y). Head = today's actual position; the four-week
    trail is smoothed and fades and thins towards the past, so the direction of travel reads at a glance."""
    from matplotlib.collections import LineCollection
    register_fonts()
    plt.rcParams["font.family"] = FONT
    col = {"Bullish": "#3BAF90", "Bearish": "#AC5D85", "Bearish_LM": "#AC5D85"}
    fig, ax = plt.subplots(figsize=size, dpi=200)
    items = []
    for t, g in pts.groupby("ticker"):
        g = g.sort_values("k", ascending=False)
        c = col.get(verdicts.get(t), "#4B5F80")
        xy = _curve(g[["x", "y"]].to_numpy())
        n = len(xy) - 1
        segs = [xy[i:i + 2] for i in range(n)]
        f = np.linspace(0.0, 1.0, n) if n > 1 else np.array([1.0])        # 0 = oldest, 1 = newest segment
        rgba = [matplotlib.colors.to_rgba(c, 0.12 + 0.68 * v) for v in f]
        ax.add_collection(LineCollection(segs, colors=rgba, linewidths=0.6 + 2.0 * f, capstyle="round", joinstyle="round", zorder=2))
        ax.scatter(xy[-1:, 0], xy[-1:, 1], s=58, color=c, edgecolors="white", linewidths=0.9, zorder=4)
        items.append(dict(x=float(xy[-1, 0]), y=float(xy[-1, 1]), label=labels.get(t, t),
                          move=float(np.hypot(*(xy[-1] - xy[0])))))
    ax.autoscale_view()
    xl, yl = ax.get_xlim(), ax.get_ylim()
    m = max(abs(xl[0]), abs(xl[1])) * 1.08, max(abs(yl[0]), abs(yl[1])) * 1.08
    ax.set_xlim(-m[0], m[0])
    ax.set_ylim(-m[1], m[1])
    for (qx, qy), qc in (((1, 1), "#3BAF90"), ((-1, -1), "#AC5D85")):                # light tint: leading and lagging quadrants
        ax.fill_between([0, qx * m[0]], 0, qy * m[1], color=qc, alpha=0.045, lw=0, zorder=0)
    ax.axhline(0, color="#B8BFCC", lw=0.9, zorder=1)
    ax.axvline(0, color="#B8BFCC", lw=0.9, zorder=1)
    kw = dict(fontsize=9, fontweight="bold", alpha=0.9)
    ax.text(m[0], m[1], "Leading", ha="right", va="top", color="#3BAF90", **kw)
    ax.text(m[0], -m[1], "Weakening", ha="right", va="bottom", color="#4B5F80", **kw)
    ax.text(-m[0], -m[1], "Lagging", ha="left", va="bottom", color="#AC5D85", **kw)
    ax.text(-m[0], m[1], "Improving", ha="left", va="top", color="#4B5F80", **kw)
    ax.set_xlabel(f"Relative strength vs its 200-day average, % (against the {bench_name})", fontsize=8.5, color="#202945")
    ax.set_ylabel("Relative strength, 3-month change, %", fontsize=8.5, color="#202945")
    ax.tick_params(labelsize=7.5, colors="#4B5F80")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#B8BFCC")
    fig.tight_layout()
    _place_labels(ax, fig, sorted(items, key=lambda it: -it["move"]))
    fig.savefig(out)
    plt.close(fig)
    return out


def _sort(df):
    df = df.copy()
    df["vo"] = df.verdict.map(V_ORDER).fillna(9)
    df["ro"] = df.rel_state.map(REL_ORDER).fillna(9)
    return df.sort_values(["vo", "ro", "rs_chg63"], ascending=[True, True, False])


PREFIXES = ("S&P 500 ", "Stoxx 600 ", "MSCI Europe ", "MSCI Japan ", "MSCI EM ")


def short_name(n: str) -> str:
    for p in PREFIXES:
        if n.startswith(p):
            return n[len(p):]
    return n


SLOPE_TXT = {"rising": "▲ Rising", "flat": "◆ Flat", "falling": "▼ Falling"}
SLOPE_COL = {"rising": MINT, "flat": BLUEB, "falling": MULB}
REL_TXT = {"Outperform": "▲ Outperform", "Neutral": "◆ Neutral", "Underperform": "▼ Underperform"}
REL_COLOUR = {"Outperform": MINT, "Neutral": BLUEB, "Underperform": MULB}
_NA = {"fill": "E9ECF1", "color": GREY, "align": PP_ALIGN.CENTER}


def _badge(colour):
    """Same look as the trend verdict cell: white bold text on the Syz colour."""
    return {"fill": colour, "color": "FFFFFF", "bold": True, "align": PP_ALIGN.CENTER}


def _slope_cell(v):
    return (SLOPE_TXT[v], _badge(SLOPE_COL[v])) if v in SLOPE_TXT else (EN_DASH, _NA)


def _rel_cell(v):
    return (REL_TXT[v], _badge(REL_COLOUR[v])) if v in REL_TXT else (EN_DASH, _NA)


def index_table(deck, df, title, subtitle, bench, asof, note, rs=True, first_is_bench=False, strip=True):
    """Index dashboard: absolute momentum, relative strength against `bench`, trend verdict. The subtitle goes to the
    footnote (the column-group labels sit where a subtitle would)."""
    s = deck.titled(title, "")
    note = f"{subtitle}. {note}" if subtitle else note
    hdr = ["Index", "200-day", "vs 200d", "1m", "3m", "12m", "vs 52w high"] + (["Rel. trend", "RS 3m"] if rs else []) + ["Trend"]
    col_w = [2.6, 1.0, 0.75, 0.7, 0.7, 0.75, 0.9] + ([1.3, 0.75] if rs else []) + [1.15]
    k = sum(col_w)
    col_w = [w_ * W / k for w_ in col_w]
    xs = [X0 + sum(col_w[:j]) for j in range(len(col_w) + 1)]
    groups = [("Absolute momentum", 1, 6, NAVY)] + ([(f"vs {bench}", 7, 8, ORANGE)] if rs else []) + [("Verdict", len(hdr) - 1, len(hdr) - 1, BLUEB)]
    for lab, a_, b_, col in groups:
        box(s, xs[a_] + 0.02, 2.2, xs[b_ + 1] - xs[a_] - 0.04, 0.24, col, radius=0.25)
        text(s, xs[a_], 2.2, xs[b_ + 1] - xs[a_], 0.24, lab, size=9, color="FFFFFF", bold=True, align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE)
    rows, st = [], {}
    for i, r in enumerate(df.itertuples()):
        is_b = first_is_bench and i == 0
        stxt, sst = _slope_cell(r.slope200)
        rtxt, rst = _rel_cell(r.rel_state)
        row = [r.name if (is_b or not strip) else short_name(r.name), stxt, _p(r.vs200), _p(r.chg1m), _p(r.chg3m), _p(r.chg12m),
               _p(r.from_hi52)]
        if rs:
            row += [EN_DASH if is_b else rtxt, EN_DASH if is_b else _p(r.rs_chg63)]
        row.append(_vtxt(r.verdict))
        rows.append(row)
        st[(i, 0)] = {"bold": is_b, "align": PP_ALIGN.LEFT}
        for j, v in ((2, r.vs200), (3, r.chg1m), (4, r.chg3m), (5, r.chg12m)):
            st[(i, j)] = _posneg(v)
        st[(i, 6)] = {"color": MINT if (pd.notna(r.from_hi52) and r.from_hi52 >= -0.05) else NAVY, "align": PP_ALIGN.RIGHT}
        if rs and not is_b:
            st[(i, 7)] = rst
            st[(i, 8)] = _posneg(r.rs_chg63)
        if is_b:
            for j in range(len(hdr) - 1):
                st[(i, j)] = {**st.get((i, j), {}), "fill": "FFE9D6"}
        st[(i, 1)] = sst
        st[(i, len(hdr) - 1)] = _vstyle(r.verdict)
    rh = min(0.32, 5.0 / (len(rows) + 1))
    table(s, X0, 2.5, W, hdr, rows, col_w, row_h=rh, size=9.5 if rh >= 0.26 else 8, styles=st)
    source(s, asof, note)
    return s


def _family(v):
    return "Bullish" if v == "Bullish" else "Bearish" if str(v).startswith("Bearish") else "Neutral" if v in VGLYPH else None


def key_readings(df: pd.DataFrame):
    """Facts for the key-readings page: Bullish regions, regions that Outperform, and three columns of bullet lines."""
    by_t = df.set_index("ticker")
    sect = df[df.sector_key.notna() & df.group.str.contains("Sectors", na=False)]
    ratios = df[df.group.str.endswith("Ratios", na=False)]
    acwi = by_t.loc["MXWD Index"] if "MXWD Index" in by_t.index else None
    reg_t = (("US", "MXUS Index"), ("Europe", "MXEU Index"), ("Japan", "MXJP Index"), ("EM", "MXEF Index"))
    nb_reg = [REGION_NAME[r] for r, t in reg_t if t in by_t.index and by_t.loc[t].verdict == "Bullish"]
    out_reg = [REGION_NAME[r] for r, t in reg_t if t in by_t.index and by_t.loc[t].rel_state == "Outperform"]
    cols = [("Regions", [f"Bullish: {', '.join(nb_reg) or 'none'}.", f"Outperform against the ACWI: {', '.join(out_reg) or 'none'}."]
             + ([f"MSCI ACWI: {VLABEL.get(acwi.verdict, acwi.verdict)}, {_p(acwi.vs200)} vs its 200-day."] if acwi is not None else []))]
    lines = []
    for reg, bench, bname, sg, *_ in REGIONS:
        x = sect[sect.group == sg]
        if len(x):
            lead = x.sort_values("rs_chg63", ascending=False).iloc[0]
            lines.append(f"{REGION_NAME[reg]}: {int((x.verdict == 'Bullish').sum())} of {len(x)} Bullish; "
                         f"RS 3m leader {short_name(lead['name'])} ({_p(lead.rs_chg63)}).")
    cols.append(("Sectors", lines))
    lines = []
    for r in ratios.itertuples():
        spec = next(x for x in RATIOS if x[3] == r.name)
        fam = _family(r.verdict)
        if fam == "Bullish":
            lines.append(f"{r.name}: uptrend – {spec[4]} leads.")
        elif fam == "Bearish":
            lines.append(f"{r.name}: downtrend – {spec[5]} leads.")
    cols.append(("Style & size (ratio trends)", lines or ["No ratio in a Bullish or Bearish trend."]))
    return nb_reg, out_reg, cols


def _cell_lines(cell, left, right, top="FFFFFF", bottom="FFFFFF", w=19050):
    """Explicit cell borders (None = no line), so every separation in the map has the same width (1.5 pt)."""
    from pptx.oxml.ns import qn
    from lxml import etree
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        for old in tcPr.findall(qn(tag)):
            tcPr.remove(old)
    for k, (tag, colour) in enumerate((("a:lnL", left), ("a:lnR", right), ("a:lnT", top), ("a:lnB", bottom))):
        ln = etree.SubElement(tcPr, qn(tag))
        tcPr.remove(ln); tcPr.insert(k, ln)
        if colour is None:
            ln.set("w", "0"); etree.SubElement(ln, qn("a:noFill"))
        else:
            ln.set("w", str(w)); ln.set("cap", "flat"); ln.set("cmpd", "sng"); ln.set("algn", "ctr")
            sf = etree.SubElement(ln, qn("a:solidFill")); etree.SubElement(sf, qn("a:srgbClr")).set("val", colour)
            etree.SubElement(ln, qn("a:prstDash")).set("val", "solid")


def _words(label):
    """"9 months ago" -> "nine months ago" (titles read better without two numbers side by side)."""
    n, _, rest = label.partition(" ")
    return {"3": "three", "6": "six", "9": "nine", "12": "twelve"}.get(n, n) + " " + rest


def split_map_page(deck, sect, title, asof, note, subtitle=None, *, keys=None, find=None, right=None, right_hdr=None,
                   first="Sector", missing="n/a – series discontinued"):
    """Region map, each cell in two halves: 200-day direction (left) | a second reading (right).
    Default = the sector map: `sect` rows with group, sector_key, slope200, rel_state; right half = relative trend.
    The style & size map passes its own row keys, lookup, right-half reading and header. Every separation is the same
    1.5 pt white line."""
    keys = keys or SECTOR_KEYS
    find = find or (lambda key, R_: (lambda x: x.iloc[0] if len(x) else None)(sect[(sect.group == R_[3]) & (sect.sector_key == key)]))
    right = right or (lambda r: _rel_cell(r.rel_state))
    right_hdr = right_hdr or (lambda R_: f"vs {R_[2]}")
    hdr, col_w = [first], [1.75]
    for r_ in REGIONS:
        hdr += [REGION_NAME[r_[0]], right_hdr(r_)]
        col_w += [0.88, 1.2]
    col_w = [w_ * W / sum(col_w) for w_ in col_w]
    rows, st, gone = [], {}, []
    for i, (key, sname) in enumerate(keys):
        row = [sname]
        st[(i, 0)] = {"bold": True, "align": PP_ALIGN.LEFT}
        for k, R_ in enumerate(REGIONS):
            r = find(key, R_)
            if r is None:
                gone.append((i + 1, 1 + 2 * k))
                row += [missing, ""]
                st[(i, len(row) - 2)] = dict(_NA); st[(i, len(row) - 1)] = dict(_NA)
            else:
                for txt, sty in (_slope_cell(r.slope200), right(r)):
                    row.append(txt); st[(i, len(row) - 1)] = sty
        rows.append(row)
    s = deck.titled(title, subtitle or "In each region – left: momentum (direction of the 200-day average); right: relative trend "
                                      "against the benchmark named above it")
    gt = table(s, X0, 2.5, W, hdr, rows, col_w, row_h=0.41, size=8, styles=st)
    n_col = len(hdr)
    for i in range(len(rows) + 1):
        for c in range(n_col):
            _cell_lines(gt.cell(i, c), "FFFFFF", "FFFFFF")
    for k in range(len(REGIONS)):                      # header: region over the momentum half, its benchmark over the relative half
        a_, b_ = gt.cell(0, 1 + 2 * k), gt.cell(0, 2 + 2 * k)
        for c in (a_, b_):
            c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        b_.text_frame.paragraphs[0].runs[0].font.bold = False
        _cell_lines(a_, "FFFFFF", None); _cell_lines(b_, None, "FFFFFF")      # one white line per region, none inside it
    for i, c in gone:                                  # a discontinued series: one grey cell over both halves
        gt.cell(i, c).merge(gt.cell(i, c + 1))
    source(s, asof, note)
    return s


def evolution_page(deck, sect, history, asof, note):
    """How the map has moved: sectors with a rising 200-day, Outperform and Bullish, per region, today against the earlier dates.
    history: [(label, date, frame)] oldest first; frame has ticker, slope200, rel_state, verdict (same rules, data up to that date)."""
    tick = {reg: list(sect[sect.group == sg].ticker) for reg, _b, _n, sg, *_r in REGIONS}
    tick["All"] = list(sect.ticker)
    now = sect.set_index("ticker")[["slope200", "rel_state", "verdict"]]
    frames = [(lab, f.set_index("ticker")) for lab, _d, f in history] + [("now", now)]
    meas = [("Rising 200-day", lambda f: f.slope200 == "rising", MINT), ("Outperform", lambda f: f.rel_state == "Outperform", ORANGE),
            ("Bullish verdict", lambda f: f.verdict == "Bullish", NAVY)]
    hdr = ["Region", "Sectors"] + [(lab.split()[0] + "m" if lab != "now" else "now") for _m in meas for lab, _f in frames]
    n_f = len(frames)
    col_w = [1.9, 0.75] + [0.62] * (n_f * len(meas))
    col_w = [w_ * W / sum(col_w) for w_ in col_w]
    rows, st, tot = [], {}, {}
    order = [r_[0] for r_ in REGIONS] + ["All"]
    for i, reg in enumerate(order):
        row = [REGION_NAME.get(reg, "All four regions"), str(len(tick[reg]))]
        st[(i, 0)] = {"bold": reg == "All", "align": PP_ALIGN.LEFT}
        st[(i, 1)] = {"align": PP_ALIGN.CENTER, "color": BLUEB}
        for m, (mname, fn, colour) in enumerate(meas):
            vals = []
            for lab, f in frames:
                g = f.reindex(tick[reg])
                vals.append(int(fn(g).sum()))
            tot[(reg, mname)] = vals
            for k, v in enumerate(vals):
                j = 2 + m * n_f + k
                row.append(str(v))
                last = k == n_f - 1
                st[(i, j)] = {"align": PP_ALIGN.CENTER, "bold": last or reg == "All",
                              "color": (MINT if v > vals[-2] else MULB if v < vals[-2] else NAVY) if last else BLUEB}
        if reg == "All":
            for j in range(len(hdr)):
                st[(i, j)] = {**st.get((i, j), {}), "fill": "FFE9D6"}
        rows.append(row)
    a = tot[("All", "Rising 200-day")]; o = tot[("All", "Outperform")]
    first = _words(history[0][0])
    s = deck.titled(f"Sector map over time: rising 200-day {a[-1]} of {len(tick['All'])}, was {a[0]}", "")
    xs = [X0 + sum(col_w[:j]) for j in range(len(col_w) + 1)]
    for m, (mname, _fn, colour) in enumerate(meas):
        a_, b_ = 2 + m * n_f, 1 + (m + 1) * n_f
        box(s, xs[a_] + 0.02, 2.2, xs[b_ + 1] - xs[a_] - 0.04, 0.24, colour, radius=0.25)
        text(s, xs[a_], 2.2, xs[b_ + 1] - xs[a_], 0.24, mname, size=9, color="FFFFFF", bold=True, align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE)
    gt = table(s, X0, 2.5, W, hdr, rows, col_w, row_h=0.42, size=10, styles=st)
    for j in range(1, len(hdr)):
        gt.cell(0, j).text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    dates = "; ".join(f"{lab}: data to {d.day} {d:%B %Y}" for lab, d, _f in history)
    source(s, asof, f"Title: today against {first}. Number of sector indices in each state, same rules applied to the data available on each date ({dates}). "
                    f"\"now\" in green when higher than three months ago, in purple when lower. " + note)
    return s


def _where(r) -> str:
    g = r.group if isinstance(r.group, str) else ""
    if g.endswith("Ratios"):
        return "Style & size ratio"
    if g == "Regions":
        return "Region (vs MSCI ACWI)"
    for reg, _b, _bn, sg, ig, styg in REGIONS:
        if g in (sg, ig, styg):
            kind = "sector" if g == sg else ("supersector" if reg == "Europe" else "industry group") if g == ig else "style & size"
            return f"{'EM' if reg == 'EM' else REGION_NAME[reg]} · {kind}"
    return g


def breakout_rows(df: pd.DataFrame) -> list[tuple]:
    """(row, prefix, up) for every series with a breakout (bo) or breakdown (bd): breakouts first, most recent break first."""
    out = []
    for p, up in (("bo", True), ("bd", False)):
        if p not in df.columns:
            continue
        x = df[df[p].notna()].copy()
        x["_o"] = x[f"{p}_up"].abs()
        out += [(r, p, up) for r in x.sort_values([f"{p}_wk", "_o"], ascending=[True, False]).itertuples()]
    return out


def breakout_pages(deck, df: pd.DataFrame, asof: str, per_page: int = 16):
    """'Breakouts and breakdowns': screen filter (`trend.breakout`, daily closes), never part of the verdict."""
    rows_ = breakout_rows(df)
    nbo = sum(1 for *_x, up in rows_ if up)
    title = f"Breakouts and breakdowns: {nbo} breakout{'s' if nbo != 1 else ''}, {len(rows_) - nbo} breakdown{'s' if len(rows_) - nbo != 1 else ''} in the last 20 trading days"
    note = ("Screen filter, not part of the verdict. Breakout: first close above a resistance within the last 20 trading days, a close since then ≥ 2% above it, "
            "the last close still above; breakdown: the exact mirror below a support. Levels: 52-week base (highest / lowest close of the prior 252 days, "
            "set ≥ 65 days before the break) or ≥ 2 swing highs / lows of the trend rule within 3%, ≥ 65 days apart. BB: a close since the break outside "
            "the 100-day 2σ Bollinger band. Level dashed in the chart.")
    if not rows_:
        s = deck.titled(title, "")
        text(s, X0, 2.6, W, 0.4, "No index or ratio broke out or broke down in the last 20 trading days.", size=12, color=NAVY)
        source(s, asof, note)
        return
    hdr = ["Index / ratio", "Where", "Signal", "Level broken", "Level", "vs level", "Trend", "Rel. trend"]
    col_w = [2.3, 1.75, 0.95, 2.75, 0.8, 0.75, 1.1, 1.3]
    k = sum(col_w)
    col_w = [w_ * W / k for w_ in col_w]
    for page in range(0, len(rows_), per_page):
        chunk = rows_[page:page + per_page]
        s = deck.titled(title + (f" ({page // per_page + 1})" if len(rows_) > per_page else ""), "")
        rows, st = [], {}
        for i, (r, p, up) in enumerate(chunk):
            g = lambda f: getattr(r, f"{p}_{f}")
            kind = getattr(r, p)
            sw = f"{int(g('n'))} swing {'highs' if up else 'lows'}"
            lvl = {"A": "52-week base", "B": sw, "A+B": f"Base + {sw}"}.get(kind, kind)
            age, wk = int(g("age")), int(g("wk"))
            age_t = f"{age / 252:.1f} yrs" if age >= 252 else f"{round(age / 21)} months"
            lvl += (" · BB" if bool(g("bb")) else "") + f" · {'today' if wk == 0 else f'{wk} d ago'} · level {age_t} old"
            is_ratio = isinstance(r.group, str) and r.group.endswith("Ratios")
            rtxt, rst = _rel_cell(r.rel_state) if not is_ratio else (EN_DASH, _NA)
            rows.append([r.name if is_ratio else short_name(r.name), _where(r), "Breakout" if up else "Breakdown", lvl,
                         num(g("lv"), int(r.decimals)), _p(g("up")), _vtxt(r.verdict), rtxt])
            st[(i, 0)] = {"align": PP_ALIGN.LEFT}
            st[(i, 2)] = _badge(MINT if up else MULB)
            st[(i, 5)] = _posneg(g("up"))
            st[(i, 6)] = _vstyle(r.verdict)
            st[(i, 7)] = rst
        rh = min(0.32, 5.0 / (len(rows) + 1))
        table(s, X0, 2.3, W, hdr, rows, col_w, row_h=rh, size=9 if rh >= 0.26 else 8, styles=st)
        source(s, asof, note)


def build_sector_style(df: pd.DataFrame, charts: dict, maps: dict, out: Path, template: Path, *, edition: str, asof: str,
                       dropped: list[str], draft: bool = True, history: list | None = None) -> Path:
    """df: one row per universe ticker with instrument_table + add_momentum columns and region / sector_key / group."""
    deck = Deck(template)
    by_t = df.set_index("ticker")
    gl = lambda g: df[df.group == g]
    regions = gl("Regions")
    acwi = by_t.loc["MXWD Index"] if "MXWD Index" in by_t.index else None
    sect = df[df.sector_key.notna() & df.group.str.contains("Sectors", na=False)]
    ratios = df[df.group.str.endswith("Ratios", na=False)]
    drop_note = (" Left out: " + "; ".join(dropped) + ".") if dropped else ""
    rs_note = "Rel. trend: direction of the 200-day average of index ÷ benchmark over 20 trading days (rising = Outperform, falling = Underperform); RS 3m: 3-month change in relative strength."

    # ── cover
    s = deck.slide(L_COVER)
    for ph in list(s.placeholders):
        i = ph.placeholder_format.idx
        if i == 0:
            ph.text = "Sectors & Style – Technical review"
        elif i == 13:
            ph.text = edition.upper()
        else:
            ph._element.getparent().remove(ph._element)
    box(s, 5.85, 0, 5.85, 8.27, NAVY, radius=0)
    text(s, 6.45, 1.7, 4.8, 0.4, "FOUR REGIONS AGAINST THE MSCI ACWI", size=11, color=AMBER, bold=True)
    for k, (reg, bench, bname, *_rest) in enumerate(REGIONS):
        t = {"US": "MXUS Index", "Europe": "MXEU Index", "Japan": "MXJP Index", "EM": "MXEF Index"}[reg]
        if t not in by_t.index:
            continue
        r = by_t.loc[t]
        fam = _family(r.verdict)
        col = {"Bullish": MINT, "Bearish": "E6A4AD"}.get(fam, SKY)
        y = 2.35 + k * 1.05
        text(s, 6.45, y, 2.6, 0.5, REGION_NAME[reg], size=16, color="FFFFFF", bold=True)
        text(s, 6.45, y + 0.42, 4.6, 0.4, [[(f"{VGLYPH.get(r.verdict, '')} {VLABEL.get(r.verdict, r.verdict)}", {"color": col, "bold": True}),
                                           (f"   {_rel(r.rel_state)} · RS 3m {_p(r.rs_chg63)}", {"color": "C9D1E2"})]], size=11)
    text(s, 6.45, 6.75, 4.6, 0.3, f"{len(sect)} sector indices · {len(ratios)} style & size ratios", size=10, color=GREY)
    text(s, 0.73, 7.45, 4.8, 0.3, "Florian Marini, CFA, CMT – Head of Research", size=10, color=BLUEB)
    if draft:
        text(s, 0.73, 4.75, 4.8, 0.3, "DRAFT – FOR INTERNAL REVIEW", size=10, color=ORANGE, bold=True)

    # ── key readings (facts only)
    nb_reg, out_reg, cols = key_readings(df)
    s = deck.titled(f"Key readings: {len(nb_reg)} of 4 regions Bullish, {len(out_reg)} Outperform against the MSCI ACWI",
                    "Rules-based facts from the trend engine; no published view")
    est = max(sum(-(-len(l) // 44) for l in ls) for _, ls in cols)        # wrapped lines at 10 pt in 3.0 in
    bh = min(4.45, 0.3 + est * 0.19)
    for k, (lab, ls) in enumerate(cols):
        x0 = X0 + k * 3.47
        box(s, x0, 2.45, 3.3, 0.42, NAVY if k % 2 else ORANGE)
        text(s, x0 + 0.15, 2.45, 3.0, 0.42, lab, size=11.5, color="FFFFFF", bold=True, anchor=MSO_ANCHOR.MIDDLE)
        box(s, x0, 2.95, 3.3, bh, "F6F7F9")
        text(s, x0 + 0.15, 3.07, 3.0, bh - 0.15, [[("• " + l, {})] for l in ls], size=10 if est < 20 else 9)
    source(s, asof, "Ratio trends: the trend rules applied to the ratio of the two indices; Neutral ratios are not listed." + drop_note)

    # ── breakouts and breakdowns (screen filter)
    breakout_pages(deck, df, asof)

    # ── regions against the ACWI
    reg_df = pd.concat([regions[regions.ticker == "MXWD Index"], _sort(regions[regions.ticker != "MXWD Index"])])
    index_table(deck, reg_df, f"Regions: {len(out_reg)} of 4 Outperform against the MSCI ACWI",
                "MSCI indices in USD; relative strength against the MSCI ACWI", "MSCI ACWI", asof, rs_note, first_is_bench=True)
    if "regions" in maps:
        s = deck.titled("Rotation of the regions against the MSCI ACWI", "Relative trend (x) against relative momentum (y); trail: last four weeks, smoothed; dot: today")
        chart_image(s, maps["regions"], X0, 2.4, W)
        source(s, asof, "x: relative strength vs its own 200-day average. y: 3-month change of relative strength. Dot: today's actual "
                        "position; trail: the last 20 trading days, smoothed (11-day centred average, curve through 5 points), thinner and paler towards the past. "
                        "Colour: trend verdict of the index.")

    # ── global sector map: momentum | relative trend side by side in each cell, the verdict, then the evolution
    n_sect = len(sect)
    bench_note_ = ("Benchmarks: US – S&P 500 sectors vs S&P 500; Europe, Japan, EM – MSCI sector indices vs the regional MSCI index (USD). ")
    map_note = (bench_note_ + "Momentum: 20-day change of the 200-day average above +0.20% rising, within ±0.20% flat, below –0.20% falling. "
                + rs_note.split(";")[0] + "." + drop_note)

    def _cells(key, sg):
        x = sect[(sect.group == sg) & (sect.sector_key == key)]
        return x.iloc[0] if len(x) else None

    split_map_page(deck, sect, f"Global sector map: {int((sect.slope200 == 'rising').sum())} of {n_sect} rising 200-day, "
                   f"{int((sect.rel_state == 'Outperform').sum())} Outperform", asof, map_note)

    # page 2: verdict
    hdr = ["Sector"] + [REGION_NAME[r_[0]] for r_ in REGIONS]
    rows, st = [], {}
    for i, (key, sname) in enumerate(SECTOR_KEYS):
        row = [sname]
        st[(i, 0)] = {"bold": True, "align": PP_ALIGN.LEFT}
        for j_, (reg, bench, bname, sg, *_r) in enumerate(REGIONS, start=1):
            r = _cells(key, sg)
            if r is None:
                row.append("n/a – series discontinued"); st[(i, j_)] = dict(_NA)
            elif _family(r.verdict):
                row.append(_vtxt(r.verdict)); st[(i, j_)] = verdict_style(r.verdict)
            else:
                row.append("n/a – history"); st[(i, j_)] = dict(_NA)
        rows.append(row)
    s = deck.titled(f"Global sector map – verdict: {int((sect.verdict == 'Bullish').sum())} of {n_sect} sector indices Bullish",
                    "Trend verdict per sector and region")
    table(s, X0, 2.5, W, hdr, rows, [2.28, 2.0, 2.0, 2.0, 2.0], row_h=0.41, size=9, styles=st)
    source(s, asof, bench_note_ + "Verdict: rising 200-day + intact support + 50-day above the 200-day = Bullish; falling 200-day + broken "
                    "support = Bearish; in between Neutral with a tilt." + drop_note)

    if history:
        evolution_page(deck, sect, history, asof, drop_note.strip())
        lab, d_, f_ = history[-1]                      # the map as it stood on the most recent comparison date
        old = sect[["ticker", "group", "sector_key"]].merge(f_, on="ticker", how="inner")
        split_map_page(deck, old, f"{_words(lab).capitalize()}: {int((old.slope200 == 'rising').sum())} of {len(old)} rising 200-day, "
                       f"{int((old.rel_state == 'Outperform').sum())} Outperform", asof,
                       f"Same rules applied to the data to {d_.day} {d_:%B %Y}. " + map_note)

    # ── style & size ratios: same layout as the global sector map (momentum | ratio trend, one column per region)
    ratio_region = {x[3]: x[0] for x in RATIOS}
    by_name = {r.name: r for r in ratios.itertuples()}

    def _ratio(key, R_):
        for n_ in dict(STYLE_ROWS)[key]:
            if ratio_region.get(n_) == R_[0] and n_ in by_name:
                return by_name[n_]
        return None

    n_def = sum(1 for r in ratios.itertuples() if _family(r.verdict) in ("Bullish", "Bearish"))
    split_map_page(deck, None, f"Style & size: {int((ratios.slope200 == 'rising').sum())} of {len(ratios)} ratios rising, {n_def} in a defined trend",
                   asof, "Each ratio = first-named ÷ second-named, rebased to 100. Rising / Bullish: the first-named leads; falling / Bearish: "
                         "the second-named leads. Small and mid caps: US vs S&P 500, Europe vs Stoxx 600, Japan small vs TOPIX Core 30. "
                         "Quality, Momentum and Min Vol: iShares MSCI USA factor ETFs (prices). Grey: no such ratio in this document. "
                         "Ratio charts follow at the end of the document.",
                   "In each region – left: momentum (direction of the ratio's 200-day average); right: ratio trend (the trend rules on the ratio)",
                   keys=[(k_, k_) for k_, _n in STYLE_ROWS], find=_ratio,
                   right=lambda r: (_vtxt(r.verdict), verdict_style(r.verdict)) if _family(r.verdict) else ("n/a – history", dict(_NA)),
                   right_hdr=lambda R_: "ratio trend", first="Ratio", missing=EN_DASH)

    # ── regions
    for reg, bench, bname, sg, ig, styg in REGIONS:
        b = by_t.loc[bench] if bench in by_t.index else None
        x = _sort(gl(sg))
        if b is not None:
            x = pd.concat([df[df.ticker == bench], x])
        nb = int((gl(sg).verdict == "Bullish").sum())
        no = int((gl(sg).rel_state == "Outperform").sum())
        index_table(deck, x, f"{REGION_NAME[reg]}: {nb} of {len(gl(sg))} sectors Bullish, {no} Outperform against the {bname}",
                    f"{bname} and its sectors{' (USD)' if reg != 'US' else ''}", bname, asof, rs_note + drop_note, first_is_bench=b is not None)
        if f"{reg}_sectors" in maps:
            s = deck.titled(f"{REGION_NAME[reg]}: sector rotation against the {bname}",
                            "Relative trend (x) against relative momentum (y); trail: last four weeks, smoothed; dot: today")
            chart_image(s, maps[f"{reg}_sectors"], X0, 2.4, W)
            source(s, asof, "x: relative strength vs its own 200-day average. y: 3-month change of relative strength. Dot: today's actual position; "
                            "trail: the last 20 trading days, smoothed, thinner and paler towards the past. Colour: trend verdict.")
        if ig and len(gl(ig)):
            ib = "SXXP Index" if reg == "Europe" else bench
            ibn = BENCH_NAMES.get(ib, ib)
            y = _sort(gl(ig))
            y = y[y.ticker != ib]
            head = df[df.ticker == ib] if reg == "Europe" else pd.DataFrame()
            label = "Stoxx 600 supersectors" if reg == "Europe" else "S&P 500 industry groups"
            index_table(deck, pd.concat([head, y]) if len(head) else y,
                        f"{label}: {int((y.verdict == 'Bullish').sum())} of {len(y)} Bullish, "
                        f"{int((y.rel_state == 'Outperform').sum())} Outperform against the {ibn}",
                        f"{'EUR' if reg == 'Europe' else 'USD'}; sorted by trend verdict, then relative trend, then RS 3m", ibn, asof, rs_note,
                        first_is_bench=len(head) > 0)
            if f"{reg}_industries" in maps:
                s = deck.titled(f"{label}: rotation against the {ibn}", "Relative trend (x) against relative momentum (y); trail: last four weeks, smoothed; dot: today")
                chart_image(s, maps[f"{reg}_industries"], X0, 2.4, W)
                source(s, asof, "x: relative strength vs its own 200-day average. y: 3-month change of relative strength. Dot: today's actual position; "
                            "trail: the last 20 trading days, smoothed, thinner and paler towards the past. Colour: trend verdict.")
        z = gl(styg)
        z = z[~z.ticker.isin([bench])]
        if len(z):
            index_table(deck, _sort(z), f"{REGION_NAME[reg]} style & size: {int((z.verdict == 'Bullish').sum())} of {len(z)} Bullish",
                        "Each against its own benchmark (shown in the chart); ratios on the style & size page", "benchmark", asof,
                        rs_note + " Benchmarks: " + ", ".join(sorted({BENCH_NAMES.get(v, v) for v in z.benchmark.dropna()})) + ".")

    # ── method
    s = deck.titled("How to read this document", "One rule set, applied to every index and ratio")
    items = [("Trend", "Direction of the 200-day average over 20 trading days; support / resistance = last confirmed swing low / high "
                       "(1.5 × one-month-move reversal); a broken swing low stays the level until the resistance breaks."),
             ("Verdict", "Rising trend + intact support + 50-day above the 200-day = Bullish. Falling trend + broken support = Bearish. In between: Neutral, with a tilt."),
             ("Relative strength", "Relative trend: is the 200-day average of index ÷ benchmark rising (Outperform) or falling (Underperform)? RS 3m: its 3-month change. It informs, it does not change the absolute verdict."),
             ("Ratios", "Style and size as ratios (e.g. Growth ÷ Value, rebased to 100), read with the same trend rules: Bullish = numerator leads."),
             ("Rotation map", "x: relative strength vs its 200-day average; y: its 3-month change. Leading = above and rising; Weakening = above, falling; "
                              "Lagging = below, falling; Improving = below, rising.")]
    for k, (lab, body) in enumerate(items):
        y = 2.5 + k * 0.98
        box(s, X0, y, 2.2, 0.8, NAVY if k % 2 else ORANGE)
        text(s, X0 + 0.12, y, 2.0, 0.8, lab, size=12, color="FFFFFF", bold=True, anchor=MSO_ANCHOR.MIDDLE)
        text(s, X0 + 2.4, y, 7.85, 0.8, body, size=10.5, anchor=MSO_ANCHOR.MIDDLE)
    source(s, asof, "MSCI indices converted to USD by Bloomberg; S&P, Stoxx and TOPIX / Nikkei in local currency." + drop_note)

    # ── charts: regions, then each region (benchmark, sectors, industries, style), then ratios
    order = list(regions.ticker)
    for reg, bench, bname, sg, ig, styg in REGIONS:
        order += [bench] + list(_sort(gl(sg)).ticker) + (list(_sort(gl(ig)).ticker) if ig else []) + list(_sort(gl(styg)).ticker)
    rt = ratios.copy()                                 # ratio charts: by region, as before
    rt["ord"] = rt.region.map({r_[0]: i_ for i_, r_ in enumerate(REGIONS)})
    order += list(rt.sort_values(["ord"], kind="stable").ticker)
    seen = set()
    for t in order:
        if t in charts and t not in seen:
            seen.add(t)
            full_page_chart(deck, charts[t])
    deck.slide(L_DISCLAIMER)
    deck.slide(L_FINAL)
    deck.save(out)
    return out

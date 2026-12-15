"""Cross-Asset Technicals – the CIO-office top layer (HTML page, started 7 Dec 2026).

Inputs: the archive `data/crossasset/history.csv` (Bloomberg exports + the Lowry's volumes), the series list
`syztech/crossasset/universe.csv`, the ratio definitions `ratios.csv`, and – when present – the 'Analyst view' sheet
of the latest weekly workbook in `data/crossasset/exports/`. Every series is read with the trend engine in force
(`thematic.read`); nothing is filled. Sections: dashboard, changes over the week, watch list, cross-asset regime,
verdict matrix, breadth (Syz replicas), volatility and sentiment, bottom signal (only while the S&P 500 is at least
10% below its 52-week high), links to the specialist pages, method.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

from ..charts.deck_chart import deck_chart
from ..crossasset import FROM_LOWRY, legs, load_ratios, load_universe, sentiment_bands
from ..crossasset import breadth as B
from ..crossasset.history import ARCHIVE, read_archive, series as arch_series
from ..trend.breakout import DAILY, breakouts
from .commodities import _f, _s, _slug, standalone
from .thematic import read
from .weekly import VLABEL

ASSETS = Path(__file__).parent / "assets"
OUT = Path("output/html_crossasset")
BENCH = "MXWD Index"                       # relative trend of the equity lines: vs MSCI ACWI
CLASSES = ["Equities", "Rates", "Credit", "FX", "Commodities", "Crypto", "Volatility"]
ANCHOR = {"Equities": "MXWD Index", "Rates": "USGG10YR Index", "Credit": "LF98OAS Index", "FX": "DXY Curncy",
          "Commodities": "BCOMTR Index", "Crypto": "XBTUSD Curncy", "Volatility": "VIX Index"}
READS_AS = {"Rates": "yield", "Credit": "spread", "Volatility": "volatility"}   # ▲ = rising yield / wider spread / higher vol
BP_GROUPS = {"CDS"}                                                             # quoted in basis points
HELPER_GROUPS = {"Bond total return (ratios)", "Total return (ratios)"}         # used in ratios only
GROUP_LABEL = {"World sectors (ratios)": "World sectors", "World styles (ratios)": "World styles"}
LINKS = [("FX Technicals", "https://claude.ai/artifact/NdtsZAvpU3Ngj3jgCPjw8X", "45 crosses, currency strength, rotation map"),
         ("Commodities", "https://claude.ai/artifact/DdPeV7U43EWuUpWsshExtF", "63 commodities, sub-groups, ratios"),
         ("Sectors & Style", "https://claude.ai/artifact/1F6tFZo1HHJ1uN9n4gNRF2", "global sector map, style and size"),
         ("Thematic review", "https://claude.ai/artifact/2KZ9TkFxYFqKPTU1jSu3yS", "themes, clusters, shortlist")]
# Equity map (Florian, 7 Dec 2026): MSCI World on top, then North America | Europe | Asia, sectors below.
# Index and sector tickers as in the deck's Momentum sheet; each sector read against its regional index.
WORLD = "MXWO Index"
REGIONS = [("North America", "SPTR500N Index", "Sectors – North America", "S&P 500"),
           ("Europe", "M7EU Index", "Sectors – Europe", "MSCI Europe"),
           ("Asia", "MXASJ Index", "Sectors – Asia", "MSCI AC Asia ex Japan"),
           ("Japan", "M7JP Index", "Sectors – Japan", "MSCI Japan")]          # fourth column (Florian, 7 Dec 2026)
REGION_BENCH = {g: (t, lab) for _, t, g, lab in REGIONS}
SECTORS = ["Consumer Discretionary", "Consumer Staples", "Energy", "Financials", "Health Care", "Industrials",
           "Information Technology", "Materials", "Communication Services", "Utilities", "Real Estate"]
# Indices shown at the top of each region column (Florian, 7 Dec 2026), each with the benchmark of its relative trend.
# North America: price indices vs the S&P 500 price index, MSCI (net) vs the S&P 500 net; Europe: local indices vs the
# Stoxx 600, MSCI size / style vs MSCI Europe (pairing of the deck); Asia ex Japan and Japan: vs the regional MSCI index.
MAP_INDICES = {
    "North America": [("NDX Index", "SPX Index"), ("SPW Index", "SPX Index"), ("RTY Index", "SPX Index")],
    "Europe": [("SX5E Index", "SXXP Index"), ("DAX Index", "SXXP Index"), ("CAC Index", "SXXP Index"),
               ("UKX Index", "SXXP Index"), ("FTSEMIB Index", "SXXP Index"), ("IBEX Index", "SXXP Index"),
               ("SPI Index", "SXXP Index")],
    "Asia": [("SHSZ300 Index", "MXASJ Index"), ("HSI Index", "MXASJ Index"), ("HSCEI Index", "MXASJ Index"),
             ("MXCN Index", "MXASJ Index"), ("TWSE Index", "MXASJ Index"), ("KOSPI Index", "MXASJ Index"),
             ("NIFTY Index", "MXASJ Index"), ("JCI Index", "MXASJ Index"), ("VNINDEX Index", "MXASJ Index")],
    "Japan": [("NKY Index", "M7JP Index"), ("TPX Index", "M7JP Index")],
}
# Size and style rows, labelled on the left (Florian, 7 Dec 2026): one series per region and row.
# North America mid / small = S&P 400 / S&P 600 (vs the S&P 500 price index); growth / value = MSCI USA (vs S&P 500 net).
STYLE_ROWS = ["Mid caps", "Small caps", "Growth", "Value"]
MAP_STYLE = {
    "North America": [("MID Index", "SPX Index"), ("SML Index", "SPX Index"),
                      ("M1US000G Index", "SPTR500N Index"), ("M1US000V Index", "SPTR500N Index")],
    "Europe": [("MSCI_EU_MID", "M7EU Index"), ("MSCI_EU_SMALL", "M7EU Index"),
               ("MSGEUNTR Index", "M7EU Index"), ("MSVEUNTR Index", "M7EU Index")],
    "Asia": [("MMDUAAJN Index", "MXASJ Index"), ("M1ASJSC Index", "MXASJ Index"),
             ("M1ASJ00G Index", "MXASJ Index"), ("M1ASJ00V Index", "MXASJ Index")],
    "Japan": [("M7JPMC Index", "M7JP Index"), ("NCLAJN Index", "M7JP Index"),
              ("NAGLJN Index", "M7JP Index"), ("NAVLJN Index", "M7JP Index")],
}
SHORT = {"S&P 500 Equal Weighted": "S&P 500 Equal Weight", "Russell 2000": "Russell 2000", "Shanghai Shenzhen CSI 300": "CSI 300",
         "Hang Seng China Enterprises": "HSCEI", "India Nifty 50": "Nifty 50", "Jakarta Composite": "Jakarta Composite",
         "Vietnam VN Index": "VN Index"}
STALE_DAYS = 10
SUPERSECTORS: list = []        # (ticker, supersector, group) – Stoxx Europe 600, for the participation chart
SECTOR_LIST: list = []          # (ticker, sector name, group) – filled from universe.csv at build time                            # a series without a close for more than 10 days is left out and named
DD_SHOW = 0.10                             # bottom signal shown only while the S&P 500 is >= 10% below its 52-week high
NAVY, ORANGE, AMBER, MINT, MULB, BLUEB, GREY = "#202945", "#FF6C0E", "#FFA400", "#3BAF90", "#AC5D85", "#4B5F80", "#B8BFCC"
SOURCE = "Sources : Syz Research, Bloomberg"


# ---------------------------------------------------------------- readings
def _reading(s: pd.Series, b: pd.Series | None = None) -> dict:
    try:
        return read(s, b)
    except Exception as e:                                   # too short or malformed: no reading, reason kept
        return {"verdict": None, "rule": f"no reading ({e})"}


def one_month_move(s: pd.Series) -> float | None:
    """stdev of daily log returns over 100 days × √20 (the swing rule's unit); None on series with values <= 0."""
    s = s.dropna()
    if len(s) < 101 or (s <= 0).any():
        return None
    return float(np.log(s).diff().iloc[-100:].std() * np.sqrt(20))


def watch(s: pd.Series, x: dict) -> dict | None:
    """Nearest level to the last close (support below, resistance above), in one-month moves."""
    c, m = float(s.iloc[-1]), one_month_move(s)
    if not m:
        return None
    best = None
    for kind in ("support", "resistance"):
        lv = x.get(kind)
        if lv is None or (isinstance(lv, float) and np.isnan(lv)) or lv <= 0:
            continue
        if (kind == "support" and lv >= c) or (kind == "resistance" and lv <= c):
            continue                                          # already broken: not a watch level
        d = abs(np.log(c / lv)) / m
        if best is None or d < best["units"]:
            best = dict(kind=kind, level=float(lv), dist=c / lv - 1, units=round(float(d), 2),
                        origin=_s(x.get(f"{kind}_origin")))
    return best


EDITIONS = Path("data/crossasset/editions.txt")   # one data date per published edition (YYYY-MM-DD)
REF: dict = {}                                     # reference date of 'Changes': the previous edition


def previous_edition(asof: pd.Timestamp, path: Path = EDITIONS) -> pd.Timestamp:
    """Data date of the last edition before `asof` (changes are counted from it); a week earlier if none is recorded."""
    try:
        ds = [pd.Timestamp(x.strip()) for x in Path(path).read_text().split() if x.strip()]
    except OSError:
        ds = []
    ds = [d for d in ds if d < asof]
    return max(ds) if ds else asof - pd.Timedelta(days=7)


def record_edition(asof: pd.Timestamp, path: Path = EDITIONS) -> None:
    p = Path(path)
    have = set(p.read_text().split()) if p.exists() else set()
    if f"{asof:%Y-%m-%d}" not in have:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(f"{asof:%Y-%m-%d}\n")


def _ref(asof: pd.Timestamp) -> pd.Timestamp:
    return REF.get("date", asof - pd.Timedelta(days=7))


def _week_ago(s: pd.Series, asof: pd.Timestamp) -> pd.Series:
    return s[s.index <= _ref(asof)]


def _row(sid, name, cls, grp, dec, s, bench, asof, reads_as=""):
    x = _reading(s, bench)
    x1 = _reading(_week_ago(s, asof), bench[bench.index <= _ref(asof)] if bench is not None else None)
    stale = (asof - s.index[-1]).days > 10
    bp = None
    if reads_as in ("yield", "spread", "bp") and x.get("close") is not None:
        uf = 1 if reads_as == "bp" or grp in BP_GROUPS else 100   # yields and OAS quoted in %, CDS and curves in bp
        c, end = float(s.iloc[-1]), s.index[-1]
        ago = lambda m: s[s.index <= end - pd.DateOffset(months=m)]
        ch = lambda m: round((c - float(ago(m).iloc[-1])) * uf, 1) if len(ago(m)) else None
        bp = dict(d1=ch(1), d3=ch(3), d12=ch(12), d200=round((c - c / (1 + x["vs200"])) * uf, 1) if x.get("vs200") is not None else None)
    return dict(bp=bp, u="bp" if reads_as == "bp" or grp in BP_GROUPS else "", t=sid, n=name, c=cls, g=grp, dec=dec, ra=reads_as, v=_s(x.get("verdict")), rule=_s(x.get("rule")),
                v1w=_s(x1.get("verdict")), s=_s(x.get("slope200")) or None, s1w=_s(x1.get("slope200")) or None,
                close=_f(x.get("close"), 6), vs200=_f(x.get("vs200")), c1=_f(x.get("chg1m")), c3=_f(x.get("chg3m")),
                c12=_f(x.get("chg12m")), fh=_f(x.get("from_hi52")), rel=_s(x.get("rel_state")) or None,
                sup=_f(x.get("support"), 6), res=_f(x.get("resistance"), 6), so=_s(x.get("support_origin")),
                ro=_s(x.get("resistance_origin")), w=None if stale or not x.get("verdict") else watch(s, x),
                last=f"{s.index[-1]:%Y-%m-%d}", stale=stale, brk=None if stale else breaks(s), _x=x)


def breaks(s: pd.Series) -> dict | None:
    """Breakout / breakdown of the last 20 sessions (shared screen `trend.breakout`, daily clock) – a filter only, never
    part of the verdict. Compact fields for the page; None when nothing fired or the series has values <= 0."""
    r = breakouts(s, DAILY)
    out = {}
    for pre in ("bo", "bd"):
        if r.get(pre):
            out[pre] = dict(k=r[pre], lv=_f(r[f"{pre}_lv"], 6), n=int(r[f"{pre}_wk"]), age=int(r[f"{pre}_age"]),
                            up=_f(r[f"{pre}_up"]), bb=bool(r[f"{pre}_bb"]), t=int(r[f"{pre}_n"]),
                            d0=r[f"{pre}_d0"], d=r[f"{pre}_d"])
    return out or None


# ---------------------------------------------------------------- charts (breadth, sentiment)
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ..charts.syz_style import register_fonts
    fam = register_fonts()
    plt.rcParams.update({"font.family": [fam, "DejaVu Sans"], "font.size": 10, "axes.edgecolor": GREY,
                         "axes.linewidth": .8, "xtick.color": NAVY, "ytick.color": NAVY, "axes.labelcolor": NAVY})
    return plt


def _style(ax):
    import matplotlib.ticker as mt
    if ax.get_yscale() == "log":
        ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
        ax.yaxis.set_minor_formatter(mt.NullFormatter())
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#E2E6ED", lw=.6)
    ax.tick_params(labelsize=9)


def _save(fig, path: Path):
    fig.text(0.01, 0.01, SOURCE, fontsize=8, color="#5A6A88")
    png = path.with_suffix(".png")
    fig.savefig(png, dpi=150, facecolor="white")
    import matplotlib.pyplot as plt
    plt.close(fig)
    with Image.open(png) as im:
        im.convert("RGB").save(path, quality=86)
    png.unlink()
    return path


def breadth_charts(d: pd.DataFrame, pct50: dict, out: Path, S: dict | None = None) -> dict:
    """The deck's five breadth charts (`crossasset.breadth_deck`, slides 126–130) plus Buying Power / Selling Pressure and
    the share of members above their 50-day average. Returns {key: {img, facts, ...}} in page order."""
    from ..crossasset import breadth_deck as BD
    plt = _plt()
    di = d.set_index("date")
    res = {}
    res["ad"] = dict(n="NYSE stocks advance–decline line", **BD.ad_chart(plt, _style, _save, di, out))
    groups = []
    stoxx = {t: n for t, n, g in SUPERSECTORS if S and t in S and (S["SXXP Index"].index[-1] - S[t].index[-1]).days <= STALE_DAYS} \
        if S and "SXXP Index" in S else {}
    europe = (("STOXX Europe 600", "SXXP Index", None) if len(stoxx) >= 15 else ("MSCI Europe", "M7EU Index", "Sectors – Europe"))
    for title, idx, grp in (("S&P 500", "SPTR500N Index", "Sectors – North America"), europe):
        if S and idx in S:
            if grp is None:
                secs = {n: S[t] for t, n in stoxx.items()}
            else:
                secs = {nm: S[t] for t, nm, g in SECTOR_LIST if g == grp and t in S and (S[idx].index[-1] - S[t].index[-1]).days <= STALE_DAYS}
            if secs:
                groups.append((title, S[idx], secs))
    if groups:
        res["part"] = dict(n="Sector long-term momentum participation", **BD.participation_chart(plt, _style, _save, groups, out))
    res["vd"] = dict(n="Volume Demand / Volume Supply", **BD.vd_chart(plt, _style, _save, di, out))
    res["st"] = dict(n="Short-Term Buying Interest", **BD.st_chart(plt, _style, _save, di, out))
    res["thrust"] = dict(n="Breadth thrusts since 2005", **BD.thrust_chart(plt, _style, _save, di, out))
    w = di[di.index >= di.index[-1] - pd.DateOffset(years=3)]
    fig, ax = plt.subplots(figsize=(12, 4.4))
    ax.plot(w.index, w.BP, color=MINT, lw=1.3, label="Buying Power"); ax.plot(w.index, w.SP, color=MULB, lw=1.3, label="Selling Pressure")
    ax.legend(frameon=False, fontsize=8.5); _style(ax)
    ax.set_title("NYSE Buying Power vs Selling Pressure (Syz replica)", loc="left", fontsize=10, color=NAVY, fontweight="bold")
    fig.tight_layout(rect=(0, .04, 1, 1))
    res["bp"] = dict(n="Buying Power / Selling Pressure", img=f"charts/{_save(fig, out / 'br_bp.jpg').name}",
                     facts=[f"Buying Power {w.BP.iloc[-1]:.0f} vs Selling Pressure {w.SP.iloc[-1]:.0f}"])
    if pct50:
        fig, ax = plt.subplots(figsize=(12, 4.4))
        for (lab, s), c in zip(pct50.items(), (NAVY, ORANGE, BLUEB)):
            s = s[s.index >= s.index[-1] - pd.DateOffset(years=2)]
            ax.plot(s.index, s, color=c, lw=1.1, label=lab)
        ax.axhline(50, color=GREY, lw=.8); ax.set_ylim(0, 100); ax.legend(frameon=False, fontsize=8, ncol=3)
        ax.set_title("% of members above their 50-day average", loc="left", fontsize=10, color=NAVY, fontweight="bold")
        _style(ax); fig.tight_layout(rect=(0, .04, 1, 1))
        res["p50"] = dict(n="% of members above their 50-day average", img=f"charts/{_save(fig, out / 'br_p50.jpg').name}",
                          facts=[", ".join(f"{k} {float(v.iloc[-1]):.0f}%" for k, v in pct50.items())])
    return res


def sentiment_charts(S: dict, out: Path) -> dict:
    plt = _plt()
    files = {}
    if "VIX Index" in S and "VIX3M Index" in S:
        v, v3 = S["VIX Index"], S["VIX3M Index"]
        sp = (v - v3).dropna()
        v, sp = v[v.index >= v.index[-1] - pd.DateOffset(years=3)], sp[sp.index >= sp.index[-1] - pd.DateOffset(years=3)]
        fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True)
        a1.plot(v.index, v, color=NAVY, lw=1); a1.set_title("VIX", loc="left", fontsize=10, color=NAVY, fontweight="bold")
        a2.fill_between(sp.index, 0, sp, where=sp >= 0, color=MULB, alpha=.55, lw=0, label="VIX above VIX3M (inverted curve)")
        a2.fill_between(sp.index, 0, sp, where=sp < 0, color=BLUEB, alpha=.35, lw=0)
        a2.axhline(10, color=ORANGE, ls="--", lw=.9, label="10 points"); a2.legend(frameon=False, fontsize=8, loc="upper left")
        a2.set_title("VIX minus 3-month VIX (VIX3M), points", loc="left", fontsize=10, color=NAVY, fontweight="bold")
        for a in (a1, a2): _style(a)
        fig.tight_layout(rect=(0, .03, 1, 1)); files["vix"] = _save(fig, out / "se_vix.jpg")
    if "SE_AAII_BULL" in S and "SE_AAII_BEAR" in S:
        bb = (S["SE_AAII_BULL"] - S["SE_AAII_BEAR"]).dropna()
        bd = sentiment_bands(bb)
        bd = bd[bd.index >= bd.index[-1] - pd.DateOffset(years=5)]
        fig, ax = plt.subplots(figsize=(10, 4.2))
        ax.bar(bd.index, bd.value, width=5, color=[MINT if x >= 0 else MULB for x in bd.value])
        ax.plot(bd.index, bd.upper, color=NAVY, lw=.9, ls="--", label="mean ± 1 standard deviation, 52 weeks")
        ax.plot(bd.index, bd.lower, color=NAVY, lw=.9, ls="--"); ax.axhline(-20, color=ORANGE, lw=.9, label="−20")
        ax.legend(frameon=False, fontsize=8, loc="upper left")
        ax.set_title("AAII bullish minus bearish, % points (weekly)", loc="left", fontsize=10, color=NAVY, fontweight="bold")
        _style(ax); fig.tight_layout(rect=(0, .04, 1, 1)); files["aaii"] = _save(fig, out / "se_aaii.jpg")
    if "PCUSEQTR Index" in S or "MOVE Index" in S:
        fig, axs = plt.subplots(2, 1, figsize=(10, 6.2))
        if "PCUSEQTR Index" in S:
            p = S["PCUSEQTR Index"]; p = p[p.index >= p.index[-1] - pd.DateOffset(years=3)]
            axs[0].plot(p.index, p, color=GREY, lw=.6, label="daily"); axs[0].plot(p.index, p.rolling(10).mean(), color=NAVY, lw=1.2, label="10-day average")
            axs[0].legend(frameon=False, fontsize=8)
            axs[0].set_title("CBOE equity put/call ratio", loc="left", fontsize=10, color=NAVY, fontweight="bold")
        if "MOVE Index" in S:
            m = S["MOVE Index"]; m = m[m.index >= m.index[-1] - pd.DateOffset(years=3)]
            axs[1].plot(m.index, m, color=BLUEB, lw=1.1)
            axs[1].set_title("MOVE index (US rates volatility)", loc="left", fontsize=10, color=NAVY, fontweight="bold")
        for a in axs: _style(a)
        fig.tight_layout(rect=(0, .03, 1, 1)); files["pc"] = _save(fig, out / "se_pc_move.jpg")
    return {k: f"charts/{v.name}" for k, v in files.items()}


# ---------------------------------------------------------------- bottom signal (BUILD_SPEC US Equity Correction §3.3)
def _n(v: float, d: int = 1) -> str:
    """Number with the house dash for negatives."""
    return f"{v:.{d}f}".replace("-", "–\u2060")      # word joiner: the dash never wraps away from its number


def bottom_signal(d: pd.DataFrame, S: dict, window: int = 30) -> dict:
    """Status of the three conditions on the last session. Condition 2 uses VIX − VIX3M (Florian, 7 Dec 2026, in place of
    the VIX 3-month future) and the AAII bull–bear spread; JPM is used only when its series is in the archive."""
    d = d.set_index("date")
    w = d.iloc[-window:]
    t = B.thrust_days(d.reset_index()).set_index("date").iloc[-window:]
    oversold = bool((w.ST <= 66).any())
    st_min = float(w.ST.min()); st_min_date = w.ST.idxmin()
    lo = w.index[0]
    pess, why = False, []
    if "VIX Index" in S and "VIX3M Index" in S:
        sp = (S["VIX Index"] - S["VIX3M Index"]).dropna()
        sp = sp[sp.index >= lo]
        if len(sp) and sp.max() >= 10:
            pess = True; why.append(f"VIX – VIX3M reached {_n(sp.max())} on {sp.idxmax():%d %b}")
        elif len(sp):
            why.append(f"VIX – VIX3M peak {_n(sp.max())} (threshold 10)")
    if "SE_AAII_BULL" in S and "SE_AAII_BEAR" in S:
        bb = (S["SE_AAII_BULL"] - S["SE_AAII_BEAR"]).dropna()
        bb = bb[bb.index >= lo]
        if len(bb) and bb.min() <= -20:
            pess = True; why.append(f"AAII bull–bear {_n(bb.min())} on {bb.idxmin():%d %b}")
        elif len(bb):
            why.append(f"AAII bull–bear low {_n(bb.min())} (threshold –20)")
    if "SE_JPM" in S:
        j = sentiment_bands(S["SE_JPM"]); j = j[j.index >= lo]
        hit = j[(j.value <= -1.0) | (j.value < j.lower)]
        if len(hit):
            pess = True; why.append(f"JPM Global Equity Sentiment {hit.value.iloc[-1]:.2f} on {hit.index[-1]:%d %b}")
    capit = bool(t.down90.any())
    after = t[t.index > st_min_date] if oversold else t.iloc[0:0]
    up80 = after.up80 & ~after.up90
    pair = (up80 & up80.shift(1, fill_value=False)).any()
    demand = bool(oversold and pess and (after.up90.any() or pair))
    c1 = "MET" if oversold else "NOT MET"
    c2 = "MET" if pess and capit else ("PARTLY MET" if pess or capit else "NOT MET")
    c3 = "MET" if demand else ("CLOSE – NOT YET TRIGGERED" if bool(after.up80.any()) else "NOT YET")
    return dict(c=[c1, c2, c3], st_min=round(st_min), st_min_date=f"{st_min_date.day} {st_min_date:%B}",
                why="; ".join(why), capit=capit, up80=[f"{x.day} {x:%b}" for x in after.index[after.up80]],
                jpm="SE_JPM" in S)


# ---------------------------------------------------------------- analyst view
def analyst_view(exports=Path("data/crossasset/exports")) -> dict:
    from openpyxl import load_workbook
    for f in sorted(Path(exports).glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            wb = load_workbook(f, read_only=True, data_only=True)
            if "Analyst view" not in wb.sheetnames:
                continue
            kv = {str(r[0]).strip(): r[1] for r in wb["Analyst view"].iter_rows(min_row=2, values_only=True) if r and r[0]}
        except Exception:
            continue
        lines = [str(kv[k]).strip() for k in ("View – line 1", "View – line 2", "View – line 3") if kv.get(k)]
        if lines:
            return dict(lines=lines, notes=_s(kv.get("Notes for this edition")), source=f.name)
    return dict(lines=[], notes="", source="")


# ---------------------------------------------------------------- build
def build(out_dir: Path = OUT, archive=ARCHIVE, charts: bool = True) -> Path:
    arch = read_archive(archive)
    have = set(arch.id)
    u = load_universe()
    S = {sid: arch_series(arch, sid).dropna() for sid in have}
    asof = S["SPX Index"].index[-1]
    REF["date"] = previous_edition(asof)
    SUPERSECTORS[:] = [(r.ticker, r.name.replace("Stoxx Europe 600 ", ""), r.group) for r in u.itertuples()
                       if r.group == "Supersectors – Stoxx Europe 600"]
    SECTOR_LIST[:] = [(r.ticker, next((x for x in SECTORS if r.name.endswith(x)), r.name), r.group) for r in u.itertuples()
                      if r.group in REGION_BENCH and r.ticker != REGION_BENCH[r.group][0]]
    bench = S.get(BENCH)
    out_dir = Path(out_dir)
    cdir = out_dir / "charts"
    cdir.mkdir(parents=True, exist_ok=True)
    shutil.copy(ASSETS / "syz_logo.png", out_dir / "syz_logo.png")

    rows, missing = [], []
    for r in u.itertuples():
        if r.asset_class not in CLASSES or r.group in HELPER_GROUPS:
            continue
        if r.ticker not in S or len(S[r.ticker]) < 260:
            missing.append(r.name)
            continue
        if (asof - S[r.ticker].index[-1]).days > STALE_DAYS:      # stopped series: no verdict on old data
            missing.append(f"{r.name} (no close since {S[r.ticker].index[-1].day} {S[r.ticker].index[-1]:%b %Y})")
            continue
        b, bn = (bench, "MSCI ACWI") if r.asset_class == "Equities" and r.ticker != BENCH else (None, None)
        if r.group in REGION_BENCH and r.ticker != REGION_BENCH[r.group][0]:
            bt, bn = REGION_BENCH[r.group]
            b = S.get(bt)
            if b is None:
                missing.append(f"{r.name} (benchmark {bt} not in the data)")
                continue
        rows.append(_row(r.ticker, r.name, r.asset_class, GROUP_LABEL.get(r.group, r.group), int(r.decimals),
                         S[r.ticker], b, asof, READS_AS.get(r.asset_class, "")))
        rows[-1]["bn"] = bn

    ratios = []
    for q in load_ratios().itertuples():
        num, den = legs(q.numerator), legs(q.denominator)
        if any(t not in S for t in num + den):
            missing.append(q.name)
            continue
        s = _ratio_series(q.id, S)
        dec = 0 if q.kind == "spread" else 2
        ratios.append(_row(q.id, q.name, "Ratios", q.group, dec, s.dropna(), None, asof,
                           "bp" if q.kind == "spread" else ""))

    # dashboard
    dash = []
    for c in CLASSES:
        rs = [x for x in rows if x["c"] == c and x["v"]]
        fam = lambda v: "Bullish" if v == "Bullish" else "Bearish" if v.startswith("Bearish") else "Neutral"
        cnt = {k: sum(fam(x["v"]) == k for x in rs) for k in ("Bullish", "Neutral", "Bearish")}
        a = next((x for x in rows if x["t"] == ANCHOR[c]), None)
        dash.append(dict(k=c, ra=READS_AS.get(c, ""), n=len(rs), cnt=cnt, rising=sum(x["s"] == "rising" for x in rs),
                         a=None if a is None else {kk: a[kk] for kk in ("t", "n", "v", "s", "c3", "vs200")}))

    # breadth engine
    br, bot, brc = None, None, {}
    try:
        d = B.build(B.frame(arch))
        last, wk = d.iloc[-1], d[d.date <= _ref(asof)].iloc[-1]
        w30 = d.iloc[-30:]
        th = B.thrust_days(d).iloc[-30:]
        pct50 = {lab: S[sid] for lab, sid in (("S&P 500", "BR_SPX_50D"), ("S&P 400 mid caps", "BR_MID_50D"),
                                               ("S&P 600 small caps", "BR_SML_50D")) if sid in S}
        br = dict(st=int(last.ST), st1w=int(wk.ST), st_min=int(w30.ST.min()), st_min_date=f"{w30.date.iloc[w30.ST.argmin()]:%d %b %Y}",
                  bp=int(last.BP), sp=int(last.SP), bp1w=int(wk.BP), sp1w=int(wk.SP), vd=round(float(last.VD), 1),
                  vs=round(float(last.VS), 1), vd1w=round(float(wk.VD), 1),
                  p50={k: round(float(v.iloc[-1]), 1) for k, v in pct50.items()},
                  p50w={k: round(float(v[v.index <= _ref(asof)].iloc[-1]), 1) for k, v in pct50.items()},
                  thrust=[dict(d=f"{r.date:%d %b}", u=round(float(r.u_share), 1), k="90% up" if r.up90 else "90% down" if r.down90 else "80% up")
                          for r in th.itertuples() if r.up80 or r.down90],
                  asof=f"{last.date.day} {last.date:%B %Y}", fit=dict(bp=round(B.SCALE["bp_sp_mae"], 1), st=round(B.SCALE["st_mae"], 1)))
        if charts:
            brc = breadth_charts(d, pct50, cdir, S)
        spx = S["SPX Index"]
        hi = float(spx[spx.index > asof - pd.Timedelta(weeks=52)].max())
        dd = float(spx.iloc[-1] / hi - 1)
        bot = dict(dd=round(dd, 4), hi=round(hi, 2), show=dd <= -DD_SHOW)
        stale_br = (asof - last.date).days > 3                 # NYSE volumes behind the price data: not assessed
        br["stale"] = bool(stale_br)
        if stale_br:
            bot["stale"] = f"{last.date.day} {last.date:%B}"
            missing.append(f"NYSE advancing / declining volumes after {last.date.day} {last.date:%B %Y} (Lowry's sheet of the weekly workbook)")
        else:
            bot.update(bottom_signal(d, S))
    except ValueError as e:
        missing.append(str(e))

    # volatility and sentiment readings
    vol = {}
    for k, sid in (("vix", "VIX Index"), ("vix3m", "VIX3M Index"), ("move", "MOVE Index"), ("v2x", "V2X Index"), ("pc", "PCUSEQTR Index")):
        if sid in S:
            vol[k] = round(float(S[sid].iloc[-1]), 2)
    if "SE_AAII_BULL" in S and "SE_AAII_BEAR" in S:
        bd = sentiment_bands((S["SE_AAII_BULL"] - S["SE_AAII_BEAR"]).dropna()).iloc[-1]
        vol["aaii"] = dict(v=round(float(bd.value), 1), m=round(float(bd["mean"]), 1), up=round(float(bd.upper), 1),
                           lo=round(float(bd.lower), 1), d=f"{bd.name.day} {bd.name:%b %Y}")
    if "PCUSEQTR Index" in S:
        vol["pc10"] = round(float(S["PCUSEQTR Index"].rolling(10).mean().iloc[-1]), 2)
    sec = sentiment_charts(S, cdir) if charts else {}

    # series charts (house style: price, 50 / 200-day, levels, badge; equities with the RS panel vs ACWI)
    work = Path("output/crossasset/charts"); work.mkdir(parents=True, exist_ok=True)
    badges = ("Bullish", "Neutral+", "Neutral", "Neutral-", "Bearish_LM", "Bearish")
    for x in rows + ratios:
        p = cdir / f"{_slug(x['t'])}.jpg"
        if charts:
            s = S.get(x["t"]) if x["c"] != "Ratios" else None
            if s is None:
                s = _ratio_series(x["t"], S)
            row = {"ticker": x["t"].replace(" Index", "").replace(" Curncy", "").replace(" Comdty", ""), "name": x["n"],
                   "decimals": max(1, min(4, x["dec"])), "support": x["sup"], "resistance": x["res"],
                   "support_origin": x["so"], "resistance_origin": x["ro"]}
            png = work / f"{_slug(x['t'])}.png"
            try:
                bn = x.get("bn")
                b = None if not bn else bench if bn == "MSCI ACWI" else S.get(next(t for t, lab in REGION_BENCH.values() if lab == bn))
                brk = [dict(level=v["lv"], first=v["d0"], up=k == "bo") for k, v in (x.get("brk") or {}).items()]
                deck_chart(s, row, png, badge=x["v"] if x["v"] in badges else None, badge_kind="mechanical", page="a4",
                           show_band100=False, benchmark=b, benchmark_name=bn, breaks=brk)
                with Image.open(png) as im:
                    im.convert("RGB").resize((1400, int(1400 * im.height / im.width)), Image.LANCZOS).save(p, quality=84)
            except Exception as e:                              # one bad series must not stop the run
                print(f"chart skipped: {x['t']}: {e}")
        x["img"] = f"charts/{p.name}" if p.exists() else None
        x.pop("_x", None)

    # equity map: World, the three regional indices (vs MSCI World), sectors (vs their regional index)
    def cell(t, b):
        if t not in S or (b is not None and b not in S) or (asof - S[t].index[-1]).days > STALE_DAYS:
            return None
        x = _reading(S[t], S[b] if b else None)
        return dict(t=t, v=_s(x.get("verdict")), s=_s(x.get("slope200")) or None, rel=_s(x.get("rel_state")) or None,
                    c3=_f(x.get("chg3m")), brk=breaks(S[t]))
    by_group = {}
    for r in u.itertuples():
        if r.group in REGION_BENCH and r.ticker != REGION_BENCH[r.group][0]:
            by_group.setdefault(r.group, {})[r.name] = r.ticker
    emap = dict(world=dict(n="MSCI World", **(cell(WORLD, BENCH) or {})), regions=[], sectors=SECTORS)
    for reg, t, g, lab in REGIONS:
        secs = {}
        for name, tk in by_group.get(g, {}).items():
            sec = next((x for x in SECTORS if name.endswith(x)), None)
            if sec:
                secs[sec] = cell(tk, t)
        names = dict(zip(u.ticker, u.name))
        bl = {"SPX Index": "S&P 500", "SPTR500N Index": "S&P 500 net", "SXXP Index": "Stoxx 600", t: lab}
        inds = []
        for tk, bk in MAP_INDICES.get(reg, []):
            nm = names.get(tk, tk)
            nm = SHORT.get(nm, nm).replace("MSCI AC Asia ex Japan ", "MSCI Asia ex Japan ")
            c = cell(tk, bk)
            if c is None:
                missing.append(f"{nm} (equity map)")
            inds.append(dict(n=nm, vs=bl.get(bk, names.get(bk, bk)), c=c))
        style = []
        for tk, bk in MAP_STYLE.get(reg, []):
            nm = names.get(tk, tk).replace("MSCI AC Asia ex Japan ", "MSCI Asia ex Japan ")
            c = cell(tk, bk)
            if c is None:
                missing.append(f"{nm} (equity map)")
            style.append(dict(n=nm, vs=bl.get(bk, names.get(bk, bk)), c=c))
        emap["regions"].append(dict(n=reg, idx=lab, i=cell(t, WORLD), secs=secs, inds=inds, style=style))
    emap["style_rows"] = STYLE_ROWS

    data = dict(emap=emap, asof=f"{asof.day} {asof:%B %Y}", vlabel=VLABEL, rows=rows, ratios=ratios, dash=dash, br=br, brc=brc,
                vol=vol, sec=sec, bot=bot, view=analyst_view(), links=[dict(n=a, u=b, d=c) for a, b, c in LINKS],
                missing=sorted(set(missing)), wk=f"{_ref(asof).day} {_ref(asof):%B}")
    html = (ASSETS / "crossasset.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
    page = out_dir / "index.html"
    page.write_text(html, encoding="utf-8")
    record_edition(asof)
    print(f"written: {page} – changes since {_ref(asof):%Y-%m-%d} – {len(rows)} series, {len(ratios)} ratios, data to {asof.date()}; missing: {len(set(missing))}")
    return page


def standalone_light(page: Path, out: Path, width: int = 1000, quality: int = 68) -> Path:
    """One self-contained file to send by e-mail: like `commodities.standalone`, but each chart re-encoded at `width`
    pixels (JPEG `quality`) so ~200 charts fit in a file that opens quickly."""
    import base64
    import io
    import re
    h = page.read_text(encoding="utf-8")

    def emb(m):
        f = page.parent / m.group(1)
        if not f.exists():
            return m.group(0)
        if f.suffix == ".png":
            return f'"data:image/png;base64,{base64.b64encode(f.read_bytes()).decode()}"'
        with Image.open(f) as im:
            im = im.convert("RGB")
            if im.width > width:
                im = im.resize((width, int(width * im.height / im.width)), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=quality, optimize=True)
        return f'"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}"'
    h = re.sub(r'"((?:charts/[^"]+\.jpg)|syz_logo\.png)"', emb, h)
    h = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
         + h.replace("</style>", "</style>\n</head>\n<body>", 1) + "\n</body>\n</html>\n")
    out.write_text(h, encoding="utf-8")
    return out


def _ratio_series(rid: str, S: dict) -> pd.Series:
    q = next(q for q in load_ratios().itertuples() if q.id == rid)
    num, den = legs(q.numerator), legs(q.denominator)
    if q.kind == "spread":
        return ((S[num[0]] - S[den[0]]) * 100).dropna()

    def basket(ts):
        return np.exp(pd.concat([np.log(S[t]) for t in ts], axis=1, join="inner").mean(axis=1))
    if not den:
        return basket(num)
    s = (basket(num) / basket(den)).dropna()
    return s / s.iloc[0] * 100


if __name__ == "__main__":
    import sys
    pg = build(charts="--no-charts" not in sys.argv)
    d = json.loads(pg.read_text(encoding="utf-8").split("const D = ", 1)[1].split(";\n", 1)[0])
    print("standalone:", standalone_light(pg, Path("output") / f"Syz_Cross_Asset_Technicals_{d['asof'].replace(' ', '_')}.html"))

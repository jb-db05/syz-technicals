"""Master-list technical screen – weekly closes (this document only; `syztech/trend/weekly.py`).

python -m syztech.report.masterscreen -> output/html_masterlist/index.html

Each stock is read against the benchmark of its zone, both in price return and in the benchmark's currency.
Weekly dates differ by market (Friday; Thursday in the Gulf; Saturday or Sunday labels for Taiwan, Korea, India, the UAE,
Israel): every series is keyed on the Friday of its ISO week, so a stock and its benchmark are compared week for week.
Nothing is filled: a week without a close is absent.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from ..io.bloomberg_prices import load_prices
from ..trend.rules import INSUFFICIENT
from ..trend.weekly import evaluate_weekly, relative_weekly
from .weekly import VLABEL

ASSETS = Path(__file__).parent / "assets"
OUT = Path("output/html_masterlist")
FALLBACK = {"SPIX Index": ("SPI Index", "SPI (total return)")}      # used when the price index did not load; flagged
MASTER_LIST = Path("data/masterlist/New_process_Master_List_Top800.xlsx")
FOCUS_FILE = Path("data/masterlist/focus_list.txt")      # Florian's current Focus List; overrides the master-list column


def focus_list(path: Path = FOCUS_FILE) -> list[str] | None:
    if not Path(path).exists():
        return None
    return [ln.strip() for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


# the master list cuts GICS industry names at 30 characters: the full GICS names, so one industry is one entry
INDUSTRY_FULL = {"Consumer Staples Distribution": "Consumer Staples Distribution & Retail",
                 "Diversified Telecommunication": "Diversified Telecommunication Services",
                 "Electronic Equipment, Instrume": "Electronic Equipment, Instruments & Components",
                 "Health Care Equipment & Suppli": "Health Care Equipment & Supplies",
                 "Health Care Providers & Servic": "Health Care Providers & Services",
                 "Independent Power and Renewabl": "Independent Power and Renewable Electricity Producers",
                 "Real Estate Management & Devel": "Real Estate Management & Development",
                 "Semiconductors & Semiconductor": "Semiconductors & Semiconductor Equipment",
                 "Technology Hardware, Storage &": "Technology Hardware, Storage & Peripherals",
                 "Textiles, Apparel & Luxury Goo": "Textiles, Apparel & Luxury Goods",
                 "Trading Companies & Distributo": "Trading Companies & Distributors",
                 "Wireless Telecommunication Ser": "Wireless Telecommunication Services"}
TICKER_FIX = {"ETISALATUH Equity": "ETISALAT UH Equity", "GFNORTEOMM Equity": "GFNORTEO MM Equity"}
GROUPS = [("US & Canada", ["United States", "Canada"]), ("Europe ex-CH", ["Europe ex-CH"]), ("Switzerland", ["Switzerland"]),
          ("Japan", ["Japan"]), ("Developed Pacific", ["Developed Pacific"]), ("Emerging Markets", ["Emerging Markets"])]


def week_key(s: pd.Series) -> pd.Series:
    """Index every weekly close on the Friday of its ISO week (last close kept if a week has two)."""
    s = s.dropna()
    if not len(s):
        return s
    fri = s.index - pd.to_timedelta(s.index.dayofweek, unit="D") + pd.Timedelta(days=4)
    out = pd.Series(s.to_numpy(), index=fri)
    return out[~out.index.duplicated(keep="last")].sort_index()


def _chg(w: pd.Series, k: int):
    return float(w.iloc[-1] / w.iloc[-1 - k] - 1) if len(w) > k else None


def read_stock(w: pd.Series, bw: pd.Series | None) -> dict:
    r, lv = evaluate_weekly(w)
    out = dict(verdict=r.verdict, rule=r.rule, missing=r.missing, weeks=len(w), last=w.index[-1] if len(w) else None, **lv)
    if r.snapshot is not None:
        n = r.snapshot
        c = float(w.iloc[-1])
        hi = float(w.iloc[-52:].max())
        out.update(close=c, slope=n.slope200, vs40=c / n.ma200 - 1, c4=_chg(w, 4), c13=_chg(w, 13), c52=_chg(w, 52), fh=c / hi - 1)
    if bw is not None and len(w):
        b = bw[bw.index <= w.index[-1]]
        out.update(relative_weekly(w, b))
        both = pd.concat([w, b], axis=1, join="inner").dropna()
        rs = both.iloc[:, 0] / both.iloc[:, 1]
        out["rs13"] = float(rs.iloc[-1] / rs.iloc[-14] - 1) if len(rs) > 13 else None
        out["rs26"] = float(rs.iloc[-1] / rs.iloc[-27] - 1) if len(rs) > 26 else None
    return out


ADDITIONS = Path("data/masterlist/focus_additions.csv")   # Focus List names outside the master list (own export)
ADDITIONS_PRICES = Path("data/prices_masterlist_additions")


def build_screen(prices_dir="data/prices_masterlist", universe="data/universe_masterlist.csv") -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    if ADDITIONS_PRICES.exists():
        prices_dir = f"{prices_dir},{ADDITIONS_PRICES}"
    prices = load_prices(prices_dir)
    u = pd.read_csv(universe).fillna("")
    if ADDITIONS.exists():                               # names, sector (GICS from Bloomberg), zone and benchmark by listing country
        add = pd.read_csv(ADDITIONS).fillna("")
        add = add[~add.ticker.isin(u.ticker)]
        u = pd.concat([u, add.reindex(columns=u.columns, fill_value="")], ignore_index=True).fillna("")
    W = {t: week_key(prices.series(t)) for t in u.ticker if t in prices.reports}
    notes, bench_used = [], {}
    for b in sorted(set(u[u.asset_class == "equity"].benchmark)):
        if b in W and len(W[b]):
            bench_used[b] = (b, None)
        elif b in FALLBACK and FALLBACK[b][0] in W and len(W[FALLBACK[b][0]]):
            bench_used[b] = FALLBACK[b]
            notes.append(f"{b} returned no data: {FALLBACK[b][1]} is used instead, so relative strength for that zone drifts down by about the dividend yield.")
        else:
            bench_used[b] = (None, None)
            notes.append(f"{b} returned no data: no relative trend for its zone.")
    asof = max(w.index[-1] for w in W.values() if len(w))
    ml = pd.read_excel(MASTER_LIST)                       # MSCI ACWI weight of each stock, from the master list itself
    acwi = dict(zip([TICKER_FIX.get(str(t).strip(), str(t).strip()) for t in ml["Ticker"]], pd.to_numeric(ml["ACWI weight %"], errors="coerce")))
    fl = focus_list()
    if fl is not None:                                    # current Focus List from its own file
        u["focus"] = ["Yes" if t in fl else "No" for t in u.ticker]
        out_of_list = [t for t in fl if t not in set(u.ticker)]
        if out_of_list:
            notes.append(f"Focus List names outside the master list, not in the export yet: {', '.join(t.replace(' Equity', '') for t in out_of_list)}.")
    else:
        out_of_list = []
    rows = []
    for r in u[u.asset_class == "equity"].itertuples():
        w = W.get(r.ticker)
        base = dict(ticker=r.ticker, name=r.name, zone=r.zone, country=r.country, sector=r.sector or "Not classified", industry=INDUSTRY_FULL.get(str(r.industry).strip(), str(r.industry).strip()),
                    satellite=str(r.satellite).strip().lower() == "yes", focus=str(r.focus).strip().lower() == "yes",
                    bench=r.bench_name, currency=r.currency, acwi=acwi.get(r.ticker))
        if w is None or not len(w):
            rows.append({**base, "verdict": INSUFFICIENT, "rule": "no_price_series", "missing": "no weekly closes in the export", "weeks": 0})
            continue
        bt = bench_used[r.benchmark][0]
        rows.append({**base, **read_stock(w, W[bt] if bt else None)})
    S = pd.DataFrame(rows)
    S["lag"] = [(asof - d).days // 7 if pd.notna(d) else None for d in S["last"]]
    brow = []
    for b, (bt, alt) in bench_used.items():
        if bt:
            name = u.set_index("ticker").bench_name.get(b, b)
            brow.append(dict(ticker=bt, name=alt or name, zone_bench=name, **read_stock(W[bt], None)))
    B = pd.DataFrame(brow)
    return S, B, dict(focus_missing=out_of_list, asof=asof, notes=notes, n_files=len(prices.reports), weekly=W, bench_used=bench_used,
                      bench_of=dict(zip(u.ticker, u.benchmark)))


def _f(x, d=4):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), d)


def build_html(out_dir: Path = OUT) -> Path:
    S, B, meta = build_screen()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(ASSETS / "syz_logo.png", out_dir / "syz_logo.png")
    g_of = {z: g for g, zs in GROUPS for z in zs}
    # size rank in the MSCI ACWI: rank of the ACWI weight (free-float size) among the master-list stocks that carry one
    S["acwi_rank"] = pd.to_numeric(S["acwi"], errors="coerce").rank(ascending=False, method="min")
    rows = [dict(t=r.ticker, n=r.name, z=r.zone, g=g_of.get(r.zone, r.zone), co=r.country, se=r.sector, ind=r.industry, sat=bool(r.satellite), foc=bool(r.focus),
                 b=r.bench, cur=r.currency, aw=_f(r.acwi, 4), ark=int(r.acwi_rank) if pd.notna(r.acwi_rank) else None, v=r.verdict, rule=r.rule, s=getattr(r, "slope", None) if isinstance(getattr(r, "slope", None), str) else None,
                 rs=r.rel_state if isinstance(getattr(r, "rel_state", None), str) else None,
                 vs40=_f(getattr(r, "vs40", None)), c4=_f(getattr(r, "c4", None)), c13=_f(getattr(r, "c13", None)), c52=_f(getattr(r, "c52", None)),
                 fh=_f(getattr(r, "fh", None)), rs13=_f(getattr(r, "rs13", None)), rs26=_f(getattr(r, "rs26", None)), wk=int(r.weeks),
                 lag=int(r.lag) if pd.notna(r.lag) else None) for r in S.itertuples()]
    bench = [dict(t=r.ticker, n=r.name, zb=r.zone_bench, v=r.verdict, s=r.slope if isinstance(r.slope, str) else None, vs40=_f(r.vs40), c13=_f(r.c13), c52=_f(r.c52), fh=_f(r.fh))
             for r in B.itertuples()]
    # weekly closes for the charts drawn in the page: one common list of Fridays, each series = first week + values
    W = meta["weekly"]
    weeks = sorted(set().union(*[set(w.index) for w in W.values() if len(w)]))
    pos = {d_: i for i, d_ in enumerate(weeks)}

    def pack(w):
        if w is None or not len(w):
            return None
        o, e = pos[w.index[0]], pos[w.index[-1]]
        arr = [None] * (e - o + 1)
        for d_, v in w.items():
            arr[pos[d_] - o] = float(f"{v:.5g}")
        return [o, arr]
    for r in rows:
        r["p"] = pack(W.get(r["t"]))
        bt = meta["bench_used"].get(meta["bench_of"].get(r["t"]), (None,))[0]
        r["bk"] = bt
    lv = S.set_index("ticker")
    for r in rows:
        x = lv.loc[r["t"]]
        r["sup"], r["res"] = _f(x.get("support"), 6), _f(x.get("resistance"), 6)
        r["so"] = x.get("support_origin") if isinstance(x.get("support_origin"), str) else None
        r["ro"] = x.get("resistance_origin") if isinstance(x.get("resistance_origin"), str) else None
    bser = {bt: pack(W[bt]) for bt, _alt in meta["bench_used"].values() if bt}
    d = meta["asof"]
    data = dict(weeks=[f"{x:%Y-%m-%d}" for x in weeks], bser=bser, asof=f"{d.day} {d:%B %Y}", vlabel=VLABEL, rows=rows, bench=bench, notes=meta["notes"], focus_missing=[t.replace(" Equity", "") for t in meta["focus_missing"]], groups=[g for g, _ in GROUPS],
                sectors=sorted(set(S.sector)))
    html = (ASSETS / "masterscreen.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    ok = S[S.verdict != INSUFFICIENT]
    print(f"written: {out_dir / 'index.html'} – {len(S)} stocks, {len(ok)} with a verdict, week to {d.date()}; notes: {meta['notes']}")
    return out_dir / "index.html"


SAVE_STANDALONE = '''async function saveFile(name, text) {                // standalone file: an ordinary browser download
  try { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" })); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000); return "saved"; } catch (e) { return "unavailable"; }
}'''


def build_standalone(page: Path, out: Path) -> Path:
    """One self-contained HTML file from the published page: logo embedded, full document, browser download for the
    short list (the published page saves through Claude's download capability instead)."""
    import base64
    h = page.read_text(encoding="utf-8")
    logo = base64.b64encode((page.parent / "syz_logo.png").read_bytes()).decode()
    h = h.replace('src="syz_logo.png"', f'src="data:image/png;base64,{logo}"')
    i, j = h.index("/*__SAVE_BEGIN__*/"), h.index("/*__SAVE_END__*/") + len("/*__SAVE_END__*/")
    h = h[:i] + SAVE_STANDALONE + h[j:]
    h = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
         + h.replace("</style>", "</style>\n</head>\n<body>", 1) + "\n</body>\n</html>\n")
    out.write_text(h, encoding="utf-8")
    return out


if __name__ == "__main__":
    page = build_html()
    d = page.read_text(encoding="utf-8")
    import re
    wk = re.search(r'"asof": "([^"]+)"', d).group(1).replace(" ", "_")
    print("standalone:", build_standalone(page, Path("output") / f"Syz_Master_List_Technical_Screen_{wk}.html"))

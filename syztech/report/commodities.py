"""Commodities Technical Review – HTML page (same idea as Sectors & Style; daily rule).

python -m syztech.report.commodities -> output/html_commodities/index.html (+ charts) and a standalone copy

Universe: `data/universe_commodities.csv` (Florian's list, groups and sub-groups from his sheet). Every series is read with
the trend engine in force and its relative trend against the Bloomberg Commodity Index (BCOM). Series that Bloomberg
publishes once a week (container freight indices, time-charter rates) are read with the weekly version of the rule
(`syztech/trend/weekly.py`, windows ÷ 5) – a 200-bar average on weekly points would span four years. A series whose last
close is more than 10 days old is left out and named. Generic first futures are not roll-adjusted (stated on the page).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

from ..charts.deck_chart import deck_chart
from ..indicators.rs import relative_strength
from ..io.bloomberg_prices import load_prices
from ..trend.breakout import DAILY, WEEKLY, breakouts
from ..trend.weekly import evaluate_weekly, relative_weekly, week_key
from .sectorstyle import rotation_points
from .thematic import read
from .weekly import VLABEL

ASSETS = Path(__file__).parent / "assets"
OUT = Path("output/html_commodities")
BENCH, BENCH_NAME = "BCOM Index", "Bloomberg Commodity Index"
GROUPS = ["Energy", "Metals", "Agriculture", "Shipping", "Technology"]
SUB_INDEX = {"Oil Futures": "BCOMPE Index", "Refined Products": "BCOMPE Index", "Natural Gas": "BCOMNG Index", "Coal": "BCOMEN Index",
             "Base Metals": "BCOMIN Index", "Ferrous Metals": "BCOMIN Index", "Precious Metals": "BCOMPR Index",
             "Grains & Oilseeds": "BCOMGR Index", "Softs": "BCOMSO Index", "Livestock": "BCOMLI Index"}
GROUP_INDEX = {"Energy": "BCOMEN Index", "Metals": None, "Agriculture": "BCOMAG Index"}
SUB_NAMES = {"Oil Futures": "Crude oil", "Refined Products": "Refined products", "Natural Gas": "Natural gas", "Coal": "Coal",
             "Base Metals": "Base metals", "Ferrous Metals": "Ferrous metals", "Precious Metals": "Precious metals",
             "Grains & Oilseeds": "Grains & oilseeds", "Softs": "Softs", "Livestock": "Livestock", "Dry Bulk": "Dry bulk & tankers",
             "Container": "Container freight", "DRAM": "Memory chips (DRAM)", "AI tokens": "AI tokens"}
# ratios: (name, numerator, denominator, numerator leads when Bullish, denominator leads when Bearish)
RATIOS = [("Gold ÷ Silver", "XAU Curncy", "XAG Curncy", "Gold", "Silver"),
          ("Copper ÷ Gold", "HG1 Comdty", "XAU Curncy", "Copper", "Gold"),
          ("Brent ÷ Gold", "CO1 Comdty", "XAU Curncy", "Oil", "Gold"),
          ("Platinum ÷ Gold", "XPT Curncy", "XAU Curncy", "Platinum", "Gold"),
          ("Industrial ÷ Precious metals", "BCOMIN Index", "BCOMPR Index", "Industrial metals", "Precious metals"),
          ("Energy ÷ Agriculture", "BCOMEN Index", "BCOMAG Index", "Energy", "Agriculture"),
          ("European gas (TTF) ÷ US gas", "TZT1 Comdty", "NG1 Comdty", "European gas", "US gas"),
          ("Copper (Shanghai) ÷ Copper (LME)", "CU1 Comdty", "LMCADS03 Comdty", "Shanghai", "London"),
          ("Commodities ÷ Equities", "BCOM Index", "MXWD Index", "Commodities", "Equities")]
RATIO_GROUP = {"Gold ÷ Silver": "Precious metals", "Platinum ÷ Gold": "Precious metals", "Copper ÷ Gold": "Growth vs safe haven",
               "Brent ÷ Gold": "Growth vs safe haven", "Industrial ÷ Precious metals": "Growth vs safe haven",
               "Energy ÷ Agriculture": "Across groups", "European gas (TTF) ÷ US gas": "Regional spreads",
               "Copper (Shanghai) ÷ Copper (LME)": "Regional spreads", "Commodities ÷ Equities": "Cross-asset"}
STALE_DAYS = 10


def _f(x, d=4):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), d)


def _s(x):
    return "" if x is None or (isinstance(x, float) and np.isnan(x)) else str(x)


def _slug(t):
    return t.replace(" ÷ ", "_over_").replace(" ", "_").replace("/", "-").replace(":", "_")


def screen(s: pd.Series, weekly: bool) -> dict:
    """Breakout / breakdown fields (screen filter only, never part of a verdict): daily closes, or weekly closes for a
    weekly-published series. Compact keys for the page: k type, lv level, n closes since the break, age closes from the
    first touch, up last close vs the level, bb Bollinger tag, d0 first touch, d break date, unit 'day' / 'week'."""
    f = breakouts(week_key(s) if weekly else s.dropna(), WEEKLY if weekly else DAILY)
    out = {}
    for pre in ("bo", "bd"):
        if pre in f:
            out[pre] = dict(k=f[pre], lv=_f(f[f"{pre}_lv"], 6), n=int(f[f"{pre}_wk"]), age=int(f[f"{pre}_age"]), up=_f(f[f"{pre}_up"]),
                            bb=bool(f[f"{pre}_bb"]), t=int(f[f"{pre}_n"]), d0=f[f"{pre}_d0"], d=f[f"{pre}_d"], unit="week" if weekly else "day")
    return out


def _breaks(x) -> list[dict]:
    """Chart level lines for a row's breakout / breakdown."""
    return [dict(level=b["lv"], first=b["d0"], up=pre == "bo") for pre in ("bo", "bd") if (b := (x.get(pre) if isinstance(x, dict) else None))]


class _Cut:
    """The price store seen through the series already loaded (and cut at `end`)."""
    def __init__(self, S):
        self.S = S

    def series(self, t):
        return self.S[t]


def is_weekly(s: pd.Series) -> bool:
    s = s.dropna()
    return len(s) > 10 and float(s.index.to_series().diff().dt.days.median()) >= 5


def read_weekly(s: pd.Series, b: pd.Series | None) -> dict:
    """Weekly rule on a weekly-published series, with the same output fields as `thematic.read`."""
    w = week_key(s)
    r, lv = evaluate_weekly(w)
    out = dict(verdict=r.verdict, rule=r.rule, missing=r.missing, bars=len(w), last_date=s.dropna().index[-1].date(), weekly=True, **lv)
    if r.snapshot is not None:
        n, c = r.snapshot, float(w.iloc[-1])
        ch = lambda k: float(c / w.iloc[-1 - k] - 1) if len(w) > k else None
        out.update(close=c, slope200=n.slope200, vs200=c / n.ma200 - 1, chg1m=ch(4), chg3m=ch(13), chg12m=ch(52), from_hi52=c / float(w.iloc[-52:].max()) - 1)
    if b is not None:
        bw = week_key(b)
        out.update(relative_weekly(w, bw))
        rs = relative_strength(w, bw).dropna()
        out["rs3"] = float(rs.iloc[-1] / rs.iloc[-14] - 1) if len(rs) > 13 else None
    return out


def build(out_dir: Path = OUT, prices_dir="data/prices_commodities", universe="data/universe_commodities.csv", charts: bool = True,
          end: str | None = None) -> Path:
    """`end`: last completed session (YYYY-MM-DD); later values – e.g. intraday prints of a workbook pulled during the
    session – are ignored."""
    prices = load_prices(prices_dir)
    u = pd.read_csv(universe).fillna("")
    S = {t: prices.series(t).dropna() for t in u.ticker if t in prices.reports}
    if end:
        S = {t: s[s.index <= pd.Timestamp(end)] for t, s in S.items()}
    asof = max(s.index[-1] for s in S.values() if len(s))
    bcom = S[BENCH]
    dropped, rows = [], []
    for r in u.itertuples():
        s = S.get(r.ticker)
        if s is None or not len(s):
            dropped.append(f"{r.name} ({r.ticker}): no data in the export")
            continue
        if (asof - s.index[-1]).days > STALE_DAYS:
            dropped.append(f"{r.name} ({r.ticker}): last close {s.index[-1].date()}, series no longer updated")
            continue
        wk = is_weekly(s)
        b = None if r.group in ("Benchmarks", "Drivers") and r.ticker == BENCH else bcom if r.group != "Drivers" else None
        x = read_weekly(s, b) if wk else read(s, b)
        x.update(ticker=r.ticker, name=r.name, group=r.group, sub=r.sub, decimals=int(r.decimals) if r.decimals != "" else 2, weekly=wk,
                 brk=screen(s, wk))
        rows.append(x)
    D = pd.DataFrame(rows)
    # the same rules on the data available 3, 6 and 9 months before the last close (for the map's date switch)
    hist = []
    for m in (9, 6, 3):
        d0 = asof - pd.DateOffset(months=m)
        hist.append((f"{m}m", f"{m} months ago", f"{d0.day} {d0:%B %Y}"))
        b0 = bcom[bcom.index <= d0]
        for i, x in enumerate(rows):
            if x["group"] not in GROUPS:
                continue
            s0 = S[x["ticker"]]
            s0 = s0[s0.index <= d0]
            if len(s0) < 30 or (d0 - s0.index[-1]).days > STALE_DAYS:
                continue
            try:
                y = read_weekly(s0, b0) if x["weekly"] else read(s0, b0)
            except Exception:                                   # too short at that date: no reading
                continue
            x.setdefault("hist", {})[f"{m}m"] = [y.get("slope200"), y.get("rel_state"), y.get("verdict")]
    ratios = []
    for name, a, b_, la, lb in RATIOS:
        if a in S and b_ in S and len(S[a]) and len(S[b_]) and (S[a] > 0).all() and (S[b_] > 0).all():
            rs = relative_strength(S[a], S[b_]).dropna()
            x = read(rs, None)
            x.update(ticker=name, name=name, lead_a=la, lead_b=lb, group=RATIO_GROUP.get(name, "Other"), hist={}, brk=screen(rs, False))
            for m in (9, 6, 3):                                 # same rules on the data available 3, 6, 9 months ago
                r0 = rs[rs.index <= asof - pd.DateOffset(months=m)]
                try:
                    y = read(r0, None)
                    x["hist"][f"{m}m"] = [y.get("slope200"), None, y.get("verdict")]
                except Exception:
                    pass
            ratios.append(x)
    R = pd.DataFrame(ratios)

    # charts
    out_dir = Path(out_dir)
    (out_dir / "charts").mkdir(parents=True, exist_ok=True)
    shutil.copy(ASSETS / "syz_logo.png", out_dir / "syz_logo.png")
    work = Path("output/commodities/charts")
    work.mkdir(parents=True, exist_ok=True)
    img = {}
    badges = ("Bullish", "Neutral+", "Neutral", "Neutral-", "Bearish_LM", "Bearish")
    for x in D.itertuples():
        if x.weekly:
            continue                                            # daily-bar chart would mislabel a weekly series
        p = out_dir / "charts" / f"{_slug(x.ticker)}.jpg"
        if charts:
            row = {"ticker": x.ticker, "name": x.name, "decimals": x.decimals, "support": x.support, "resistance": x.resistance,
                   "support_origin": x.support_origin, "resistance_origin": x.resistance_origin}
            png = work / f"{_slug(x.ticker)}.png"
            b = bcom if x.group not in ("Drivers",) and x.ticker != BENCH else None
            try:
                deck_chart(S[x.ticker], row, png, badge=x.verdict if x.verdict in badges else None, badge_kind="mechanical",
                           benchmark=b, benchmark_name=BENCH_NAME if b is not None else None, page="a4", breaks=_breaks(x.brk))
            except Exception as e:                              # one bad series must not stop the run
                print(f"chart skipped: {x.ticker}: {e}")
                continue
            with Image.open(png) as im:
                im.convert("RGB").resize((1400, int(1400 * im.height / im.width)), Image.LANCZOS).save(p, quality=84)
        if p.exists():
            img[x.ticker] = f"charts/{p.name}"
    for x in R.itertuples():
        p = out_dir / "charts" / f"{_slug(x.ticker)}.jpg"
        if charts:
            png = work / f"{_slug(x.ticker)}.png"
            spec = next(q for q in RATIOS if q[0] == x.ticker)
            rs = relative_strength(S[spec[1]], S[spec[2]]).dropna()
            sc = lambda v: None if v is None or pd.isna(v) else v / 100                    # the chart shows the ratio ÷ 100
            row = {"ticker": x.ticker, "name": x.name, "decimals": 3, "support": sc(x.support), "resistance": sc(x.resistance),
                   "support_origin": x.support_origin, "resistance_origin": x.resistance_origin}
            try:
                brk = [dict(b, level=b["level"] / 100) for b in _breaks(x.brk)]        # the chart shows the ratio ÷ 100
                deck_chart(rs / 100, row, png, badge=x.verdict if x.verdict in badges else None, badge_kind="mechanical", page="a4", breaks=brk)
                with Image.open(png) as im:
                    im.convert("RGB").resize((1400, int(1400 * im.height / im.width)), Image.LANCZOS).save(p, quality=84)
            except Exception as e:
                print(f"chart skipped: {x.ticker}: {e}")
        if p.exists():
            img[x.ticker] = f"charts/{p.name}"

    # rotation maps against the BCOM (daily series with positive prices only)
    rot = {}
    for g in ("Energy", "Metals", "Agriculture"):
        tk = [x.ticker for x in D.itertuples() if x.group == g and not x.weekly and (S[x.ticker] > 0).all()]
        pts = rotation_points(_Cut(S), tk, BENCH)               # same closes as the readings (cut at `end`)
        if len(pts):
            ser = []
            for t, gg in pts.groupby("ticker"):
                gg = gg.sort_values("k", ascending=False)
                ser.append(dict(t=t, xy=[[round(float(a), 3), round(float(b), 3)] for a, b in zip(gg.x, gg.y)]))
            rot[g] = dict(bench="BCOM", series=ser)

    def row(x):
        g = lambda k: getattr(x, k, None)
        return dict(t=x.ticker, n=x.name, dec=int(g("decimals")) if g("decimals") is not None and not pd.isna(g("decimals")) else None, g=_s(g("group")), sub=_s(g("sub")), v=_s(x.verdict), rule=_s(x.rule), s=_s(g("slope200")) or None,
                    rs=_s(g("rel_state")) or None, vs200=_f(g("vs200")), c1=_f(g("chg1m")), c3=_f(g("chg3m")), c12=_f(g("chg12m")), fh=_f(g("from_hi52")),
                    rs3=_f(g("rs3")), rs12=_f(g("rs12")), wk=bool(g("weekly")) if g("weekly") is not None else False, img=img.get(x.ticker),
                    la=_s(g("lead_a")), lb=_s(g("lead_b")), **(g("brk") if isinstance(g("brk"), dict) else {}), h=next((r_.get("hist", {}) for r_ in rows + ratios if r_["ticker"] == x.ticker), {}))
    data = dict(hist=[dict(k=k, label=l, date=d) for k, l, d in hist], asof=f"{asof.day} {asof:%B %Y}", vlabel=VLABEL, groups=GROUPS, subnames=SUB_NAMES, subidx=SUB_INDEX, groupidx=GROUP_INDEX,
                rows=[row(x) for x in D.itertuples()], ratios=[row(x) for x in R.itertuples()], rot=rot, dropped=dropped, bench=BENCH)
    html = (ASSETS / "commodities.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
    page = out_dir / "index.html"
    page.write_text(html, encoding="utf-8")
    nbo = sum("bo" in (x.get("brk") or {}) for x in rows + ratios)
    nbd = sum("bd" in (x.get("brk") or {}) for x in rows + ratios)
    print(f"written: {page} – {len(D)} series, {len(R)} ratios, {len(img)} charts, data to {asof.date()}; "
          f"{nbo} breakouts, {nbd} breakdowns; left out: {dropped}")
    return page


def standalone(page: Path, out: Path) -> Path:
    """One self-contained file: charts and logo embedded."""
    import base64
    import re
    h = page.read_text(encoding="utf-8")

    def emb(m):
        p = page.parent / m.group(1)
        if not p.exists():
            return m.group(0)
        mime = "image/png" if p.suffix == ".png" else "image/jpeg"
        return f'"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"'
    h = re.sub(r'"((?:charts/[^"]+\.jpg)|syz_logo\.png)"', emb, h)
    h = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
         + h.replace("</style>", "</style>\n</head>\n<body>", 1) + "\n</body>\n</html>\n")
    out.write_text(h, encoding="utf-8")
    return out


if __name__ == "__main__":
    import sys
    end = sys.argv[sys.argv.index("--end") + 1] if "--end" in sys.argv else None
    pg = build(charts="--no-charts" not in sys.argv, end=end)
    d = json.loads(pg.read_text(encoding="utf-8").split("const D = ", 1)[1].split(";\n", 1)[0])
    print("standalone:", standalone(pg, Path("output") / f"Syz_Commodities_Technicals_{d['asof'].replace(' ', '_')}.html"))

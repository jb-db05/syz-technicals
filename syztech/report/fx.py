"""FX Technical Review – HTML page: matrix of crosses + currency strength (daily rule).

python -m syztech.report.fx -> output/html_fx/index.html (+ charts) and a standalone copy

Universe: `data/universe_fx.csv` – 45 crosses between 10 currencies, one series per pair in market convention (BGN closes),
plus DXY and the Bloomberg Dollar Spot Index as anchors. Each pair is read once, on its market-convention quote. The matrix
shows the same reading from the other side for the inverted pair (Bullish EURUSD = Bearish USD against EUR): the rule is not
symmetric when a series is inverted (a study on these data: the two readings mirror in 70.6% of month-ends, one side Neutral in
29.4%), so one reading per pair keeps the matrix consistent.
Currency strength: for each currency, the equal-weight index of its value against the other
nine (geometric mean of the nine crosses, from the same series – 1 ÷ close for inverted quotes, exact), read with the same rule.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

from ..charts.deck_chart import deck_chart
from ..io.bloomberg_prices import load_prices
from ..trend.breakout import DAILY, breakouts
from .commodities import _f, _s, _slug, standalone
from .thematic import read
from .weekly import VLABEL

ASSETS = Path(__file__).parent / "assets"
OUT = Path("output/html_fx")
CUR = ["USD", "EUR", "JPY", "GBP", "CHF", "CAD", "AUD", "NZD", "NOK", "SEK"]   # HKD removed: pegged to the USD (Florian, 30 Nov 2026)
CUR_NAMES = {"USD": "US dollar", "EUR": "Euro", "JPY": "Japanese yen", "GBP": "British pound", "CHF": "Swiss franc",
             "CAD": "Canadian dollar", "AUD": "Australian dollar", "NZD": "New Zealand dollar",
             "NOK": "Norwegian krone", "SEK": "Swedish krona"}
HIST_MONTHS = (9, 6, 3)
STRENGTH_CUR = CUR


def _reading(s: pd.Series) -> dict:
    x = read(s, None)
    return {k: x.get(k) for k in ("verdict", "rule", "slope200", "vs200", "chg1m", "chg3m", "chg12m", "from_hi52",
                                  "support", "resistance", "support_origin", "resistance_origin")}


def breaks_of(s: pd.Series) -> list[dict]:
    """Breakout / breakdown screen on daily closes (`syztech.trend.breakout`, DAILY clock) – a screen filter, never part of
    the verdict. A cross is screened once, on its market quote; the page shows it from both sides (a breakout of EURUSD
    is a breakdown of USD against EUR)."""
    f, out = breakouts(s, DAILY), []
    for pre, up in (("bo", True), ("bd", False)):
        if f.get(pre):
            out.append(dict(up=up, type=f[pre], level=f[f"{pre}_lv"], days=int(f[f"{pre}_wk"]), age=int(f[f"{pre}_age"]),
                            beyond=round(float(f[f"{pre}_up"]), 5), bb=bool(f[f"{pre}_bb"]), n=int(f[f"{pre}_n"]),
                            first=f[f"{pre}_d0"], d=f[f"{pre}_d"]))
    return out


def _hist(s: pd.Series, asof) -> dict:
    h = {}
    for m in HIST_MONTHS:
        s0 = s[s.index <= asof - pd.DateOffset(months=m)]
        try:
            y = read(s0, None)
            h[f"{m}m"] = [y.get("slope200"), y.get("verdict")]
        except Exception:                                       # too short at that date: no reading
            pass
    return h


def strength_indices(P: dict[str, pd.Series], pairs: dict[tuple[str, str], str]) -> pd.DataFrame:
    """Equal-weight value of each currency against the other nine, rebased to 100 – common dates only, nothing filled."""
    L = pd.DataFrame({t: np.log(P[t]) for t in pairs.values()}).dropna()
    out = {}
    for c in STRENGTH_CUR:
        parts = []
        for o in STRENGTH_CUR:
            if o == c:
                continue
            if (c, o) in pairs:
                parts.append(L[pairs[(c, o)]])                  # price of c in o
            elif (o, c) in pairs:
                parts.append(-L[pairs[(o, c)]])                 # 1 ÷ (price of o in c)
        out[c] = 100 * np.exp(sum(parts) / len(parts) - (sum(parts) / len(parts)).iloc[0])
    return pd.DataFrame(out)


def rotation_xy(s: pd.Series, tail: int = 20, step: int = 4, smooth: int = 5) -> list | None:
    """Rotation-map anchors for one series read on its own (an FX cross is already a relative price): x = close vs its
    200-day average (%), y = 3-month change (%); today's point raw, past anchors averaged over ±min(smooth, k) bars, as
    `sectorstyle.rotation_points`. Oldest first."""
    s = s.dropna()
    if len(s) < 200 + 63 + tail + smooth + 1:
        return None
    x = ((s / s.rolling(200).mean() - 1) * 100).to_numpy()
    y = ((s / s.shift(63) - 1) * 100).to_numpy()
    n, out = len(s), []
    for k in range(tail, -1, -step):
        i, h = n - 1 - k, min(smooth, k)
        out.append([round(float(x[i - h:i + h + 1].mean()), 3), round(float(y[i - h:i + h + 1].mean()), 3)])
    return out


HEDGE_TENOR_YEARS = 0.25        # 3-month forward, annualised by simple scaling (× 4)
HEDGE_MAX = 0.20                # |annualised carry vs USD| above 20%: points read on the wrong scale – left out, named
HEDGE_STALE_DAYS = 10


def hedge_factors(P: dict[str, pd.Series], fwd: pd.DataFrame, at) -> tuple[dict, list[str]]:
    """Forward ÷ spot, 3 months, for each currency against the USD (USD per unit of the currency): g[c] = F / S.
    Hedging an exposure in currency a into currency b by selling a forward 3 months: carry = g[a] ÷ g[b] − 1 (negative
    = cost, positive = pick-up); a cross forward is the ratio of its two USD legs, so the nine USD forwards give all 45.
    Points from Bloomberg (`<CCY>3M BGN Curncy`, the USD pair in market convention), divided by 10^decimals; spot and
    points on the same day (last common close ≤ `at`). Nothing filled: a currency with no recent points is left out."""
    g, out = {"USD": 1.0}, []
    at = pd.Timestamp(at)
    for f in fwd.itertuples():
        c = f.quote if f.base == "USD" else f.base
        spot = P.get(f"{f.base}{f.quote} BGN Curncy")
        pts = P.get(f.ticker)
        if spot is None or pts is None:
            out.append(c); continue
        j = pd.concat([spot, pts], axis=1, join="inner").dropna()
        j = j[j.index <= at]
        if not len(j) or (at - j.index[-1]).days > HEDGE_STALE_DAYS:
            out.append(c); continue
        s, pt = float(j.iloc[-1, 0]), float(j.iloc[-1, 1])
        r = (s + pt / 10 ** int(f.decimals)) / s                 # forward ÷ spot of the market-convention pair
        gc = r if f.quote == "USD" else 1 / r                    # USD per unit of c
        if abs((gc - 1) / HEDGE_TENOR_YEARS) > HEDGE_MAX:
            out.append(c); continue
        g[c] = gc
    return g, out


def build(out_dir: Path = OUT, prices_dir="data/prices_fx", universe="data/universe_fx.csv", charts: bool = True,
          asof=None) -> Path:
    """`asof`: last day read (an export pulled during the trading day carries an intraday print for that day –
    the edition then stops at the last completed day, as on the Thematic review)."""
    prices = load_prices(prices_dir)
    u = pd.read_csv(universe).fillna("")
    P = {t: prices.series(t).dropna() for t in u.ticker if t in prices.reports}
    if asof is not None:
        P = {t: s[s.index <= pd.Timestamp(asof)] for t, s in P.items()}
    fwd = u[u.group == "Forwards"]
    missing = [t for t in u.ticker if (t not in P or not len(P[t])) and t not in set(fwd.ticker)]
    asof = max(s.index[-1] for t, s in P.items() if len(s) and t not in set(fwd.ticker))
    hedge, hedge_out = {}, []
    for k, at in [("", asof)] + [(f"{m}m", asof - pd.DateOffset(months=m)) for m in HIST_MONTHS]:
        g, o = hedge_factors(P, fwd, at)
        hedge[k] = {c: round(v, 7) for c, v in g.items()} if len(g) > 1 else {}
        if not k:
            hedge_out = o
    u = u[u.group != "Forwards"]
    u = u[(u.group != "Crosses") | (u.base.isin(CUR) & u.quote.isin(CUR))]          # pairs of the ten currencies only
    cx = u[u.group == "Crosses"]
    pairs = {(r.base, r.quote): r.ticker for r in cx.itertuples() if r.ticker in P}

    rows = []
    for r in u.itertuples():
        if r.ticker not in P:
            continue
        s = P[r.ticker]
        x = _reading(s)
        x.update(t=r.ticker, n=f"{r.base}/{r.quote}" if r.group == "Crosses" else r.name, base=r.base, quote=r.quote or "",
                 g=r.group, sub=r.sub, dec=int(r.decimals) if r.decimals != "" else 4, h=_hist(s, asof), brk=breaks_of(s))
        rows.append(x)

    SI = strength_indices(P, pairs)
    # rotation map: every pair in both directions (the inverted one on 1 ÷ close, exact) and the strength indices
    rot = {}
    for (a, b), t in pairs.items():
        rot[a + b], rot[b + a] = rotation_xy(P[t]), rotation_xy(1 / P[t])
    for c in STRENGTH_CUR:
        rot[c] = rotation_xy(SI[c])
    rot = {k: v for k, v in rot.items() if v}
    strength = []
    for c in STRENGTH_CUR:
        s = SI[c].dropna()
        x = _reading(s)
        x.update(t=f"{c} strength", n=f"{CUR_NAMES[c]} – equal-weight index vs the other {len(STRENGTH_CUR) - 1}", base=c, quote="", g="Strength",
                 sub="", dec=1, h=_hist(s, asof), brk=breaks_of(s))
        strength.append(x)

    # charts (market-convention pairs, strength indices, anchors)
    out_dir = Path(out_dir)
    (out_dir / "charts").mkdir(parents=True, exist_ok=True)
    shutil.copy(ASSETS / "syz_logo.png", out_dir / "syz_logo.png")
    work = Path("output/fx/charts")
    work.mkdir(parents=True, exist_ok=True)
    badges = ("Bullish", "Neutral+", "Neutral", "Neutral-", "Bearish_LM", "Bearish")
    for x in rows + strength:
        p = out_dir / "charts" / f"{_slug(x['t'])}.jpg"
        if charts:
            s = SI[x["base"]].dropna() if x["g"] == "Strength" else P[x["t"]]
            row = {"ticker": x["t"].replace(" BGN Curncy", ""), "name": x["n"], "decimals": x["dec"], "support": x["support"],
                   "resistance": x["resistance"], "support_origin": x["support_origin"], "resistance_origin": x["resistance_origin"]}
            png = work / f"{_slug(x['t'])}.png"
            try:
                deck_chart(s, row, png, badge=x["verdict"] if x["verdict"] in badges else None, badge_kind="mechanical", page="a4",
                           breaks=x["brk"])
                with Image.open(png) as im:
                    im.convert("RGB").resize((1400, int(1400 * im.height / im.width)), Image.LANCZOS).save(p, quality=84)
            except Exception as e:                              # one bad series must not stop the run
                print(f"chart skipped: {x['t']}: {e}")
        x["img"] = f"charts/{p.name}" if p.exists() else None

    def row(x):
        return dict(t=x["t"], n=x["n"], b=x["base"], q=x["quote"], g=x["g"], sub=_s(x["sub"]), v=_s(x["verdict"]), rule=_s(x["rule"]),
                    s=_s(x["slope200"]) or None, vs200=_f(x["vs200"]), c1=_f(x["chg1m"]), c3=_f(x["chg3m"]), c12=_f(x["chg12m"]),
                    fh=_f(x["from_hi52"]), h=x["h"], img=x["img"], dec=x["dec"], brk=x["brk"])
    hist = [dict(k=f"{m}m", label=f"{m} months ago", date=f"{(asof - pd.DateOffset(months=m)).day} {(asof - pd.DateOffset(months=m)):%B %Y}")
            for m in HIST_MONTHS]
    data = dict(rot=rot, asof=f"{asof.day} {asof:%B %Y}", vlabel=VLABEL, cur=CUR, scur=STRENGTH_CUR, curnames=CUR_NAMES, hist=hist,
                rows=[row(x) for x in rows], strength=[row(x) for x in strength], missing=missing,
                si_start=f"{SI.index[0].day} {SI.index[0]:%B %Y}", hedge=hedge, hedge_out=hedge_out)
    html = (ASSETS / "fx.html").read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
    page = out_dir / "index.html"
    page.write_text(html, encoding="utf-8")
    nb = [f"{x['n'] if x['g'] != 'Strength' else x['t']} {'breakout' if b['up'] else 'breakdown'}" for x in rows + strength for b in x["brk"]]
    print(f"written: {page} – {len(rows)} series, {len(strength)} strength indices, data to {asof.date()}; missing: {missing}")
    print(f"breakouts / breakdowns ({len(nb)}): {', '.join(nb) or 'none'}")
    return page


if __name__ == "__main__":
    import sys
    a = sys.argv[sys.argv.index("--asof") + 1] if "--asof" in sys.argv else None
    pg = build(charts="--no-charts" not in sys.argv, asof=a)
    d = json.loads(pg.read_text(encoding="utf-8").split("const D = ", 1)[1].split(";\n", 1)[0])
    print("standalone:", standalone(pg, Path("output") / f"Syz_FX_Technicals_{d['asof'].replace(' ', '_')}.html"))

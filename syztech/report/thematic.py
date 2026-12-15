"""Thematic Technical Review – the numbers (BUILD in progress, 24 Nov 2026).

Two stages, as agreed with Florian:
  1. clusters – themes that carry the same risk (syztech.research.theme_clusters); the large Europe block is split one
     level down; inside every set of near-identical series one line is kept;
  2. technicals – every kept theme and every cluster composite is read with the trend engine in force (verdict,
     200-day direction, relative trend against the MSCI ACWI) and ranked on a momentum score.

Cluster composite: equal-weight index of the cluster's kept themes, built from daily log returns; a theme enters a day's
average only if it has a close on that day and the day before (nothing is filled).
Momentum score (ranking only, not a verdict): average over 3, 6 and 12 months of the theme's return minus the ACWI's,
each divided by the theme's own volatility scaled to the horizon. Rank = percentile among the themes (or clusters).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..indicators.rs import relative_strength
from ..io.bloomberg_prices import load_prices
from ..research.theme_clusters import average_linkage, run as run_clusters
from ..research.theme_cluster_page import NAMES
from ..trend.breakout import DAILY, breakouts
from ..trend.rules import INSUFFICIENT, evaluate
from ..trend.score import relative_verdict, resolve_levels

BENCH = "MXWD Index"
DUP_CORR = 0.95
# 24 Nov 2026 (Florian): only proper themes are clustered and shortlisted; sectors, markets / countries, styles,
# commodities and crypto are "anchors" – read with the same engine, shown for context, never on the shortlist.
TYPES_FILE = Path(__file__).parent / "assets" / "thematics_types.csv"
THEME, THEME_CUT = "Theme", 0.70
# proposed names of the theme clusters, keyed by one member (to be confirmed)
# clusters split by hand (Florian, 24 Nov 2026): themes whose fine sub-group is listed leave the cluster under the new name
SPLITS = {"TAN US Equity": ({"Batteries, lithium & rare earths", "Gold, precious metals & miners"}, "Batteries, metals & miners")}
TOP_NAMES = {"IGE US Equity": "Natural resources, energy & agriculture", "IH2O SW Equity": "Infrastructure, water & environment",
             "IBB US Equity": "Biotech, genomics & ageing", "KWEB US Equity": "China technology, gaming & social media",
             "TAN US Equity": "Clean energy – solar, wind, hydrogen", "URA US Equity": "Uranium",
             "FINX US Equity": "Digital consumer, fintech & travel", "SOXX US Equity": "Semiconductors, robotics & connected devices",
             "CLOU US Equity": "Software, cloud, cyber security & AI", "ARKK US Equity": "Disruptive innovation, IPOs & blockchain",
             "DTCR US Equity": "Data centres & digital infrastructure", "IDGT US Equity": "Data centres & digital infrastructure",
             "ITA US Equity": "Aerospace, defence & space"}
HORIZONS = (63, 126, 252)
MAX_PER_CLUSTER = 2


def _title(n: str) -> str:
    n = str(n)
    return n.title() if n.isupper() else n


def dedupe(order: list[str], C: pd.DataFrame, bars: dict[str, int]) -> tuple[list[str], dict[str, list[str]]]:
    """One line per set of near-identical series (residual correlation ≥ 0.95, linked transitively).
    Kept: a fund or share (it can be bought) before an index or a spot rate, then the longest history, then the ticker."""
    parent = {t: t for t in order}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    M = C.loc[order, order].to_numpy()
    for i, a in enumerate(order):
        for j in range(i + 1, len(order)):
            if M[i, j] >= DUP_CORR or (a.split()[0] == order[j].split()[0] and M[i, j] >= 0.80):   # or one fund on two exchanges
                parent[find(a)] = find(order[j])
    sets: dict[str, list[str]] = {}
    for t in order:
        sets.setdefault(find(t), []).append(t)
    keep, dropped = [], {}
    for g in sets.values():
        best = sorted(g, key=lambda t: (0 if t.endswith("Equity") else 1, -bars.get(t, 0), t))[0]
        keep.append(best)
        if len(g) > 1:
            dropped[best] = [t for t in g if t != best]
    return keep, dropped


def composite(series: dict[str, pd.Series]) -> pd.Series:
    """Equal-weight index (100 at the start) from daily log returns; a member counts on a day only with a close on that
    day and on its own previous trading day inside the last 5 calendar days (no filling, no stale jumps)."""
    rets = {}
    for t, s in series.items():
        s = s.dropna()
        s = s[s > 0]
        r = np.log(s).diff()
        gap = s.index.to_series().diff().dt.days
        rets[t] = r[gap <= 5]
    R = pd.DataFrame(rets).sort_index()
    avg = R.mean(axis=1, skipna=True)
    avg = avg[R.notna().sum(axis=1) >= max(1, int(np.ceil(len(series) / 2)))]
    return (100 * np.exp(avg.cumsum())).rename("composite")


def momentum_score(s: pd.Series, b: pd.Series) -> dict:
    """Relative return against the benchmark over 3 / 6 / 12 months and the volatility-adjusted average (None if short)."""
    both = pd.concat([s, b], axis=1, join="inner").dropna()
    out = {"rs3": None, "rs6": None, "rs12": None, "mom": None}
    if len(both) < 64:
        return out
    x, y = both.iloc[:, 0], both.iloc[:, 1]
    vol = np.log(x).diff().iloc[-252:].std() * np.sqrt(252)
    parts = []
    for h, k in zip(HORIZONS, ("rs3", "rs6", "rs12")):
        if len(both) > h:
            rel = (x.iloc[-1] / x.iloc[-1 - h]) / (y.iloc[-1] / y.iloc[-1 - h]) - 1
            out[k] = float(rel)
            if vol and vol > 0:
                parts.append(rel / (vol * np.sqrt(h / 252)))
    if len(parts) == len(HORIZONS):
        out["mom"] = float(np.mean(parts))
    return out


def read(s: pd.Series, b: pd.Series | None) -> dict:
    """Trend engine in force on one series: verdict, rule, 200-day direction, levels, price changes, relative trend."""
    s = s.dropna()
    sup, res, so, ro, ss, rs_ = resolve_levels(s, None, None, None, None)
    r = evaluate(s, support=sup, resistance=res, support_start=ss, resistance_start=rs_)
    out = dict(verdict=r.verdict, rule=r.rule, missing=r.missing, support=sup, resistance=res, support_origin=so, resistance_origin=ro,
               bars=len(s), last_date=s.index[-1].date() if len(s) else None)
    if r.snapshot is not None:
        n = r.snapshot
        c = float(s.iloc[-1])
        end = s.index[-1]
        w = s[(s.index > end - pd.Timedelta(weeks=52))]
        ch = lambda m: (c / float(s[s.index <= end - pd.DateOffset(months=m)].iloc[-1]) - 1) if len(s[s.index <= end - pd.DateOffset(months=m)]) else None
        out.update(close=c, slope200=n.slope200, vs200=c / n.ma200 - 1, chg1m=ch(1), chg3m=ch(3), chg12m=ch(12),
                   from_hi52=c / float(w.max()) - 1)
    if b is not None:
        b = b[b.index <= s.index[-1]]
        out.update(relative_verdict(s, b))
        out.update(momentum_score(s, b))
    return out


@dataclass
class Review:
    asof: pd.Timestamp
    themes: pd.DataFrame            # kept themes, one row each
    clusters: pd.DataFrame          # one row per cluster (sub-cluster for Europe)
    series: dict = field(default_factory=dict)      # ticker or cluster id -> price series (to asof)
    bench: pd.Series | None = None
    dropped: dict = field(default_factory=dict)     # kept ticker -> duplicates left out
    window: tuple = ()
    anchors: pd.DataFrame | None = None        # sectors, markets, styles, commodities, crypto: context only


def pct_rank(x: pd.Series) -> pd.Series:
    return (x.rank(pct=True) * 100).round()


# Frozen clusters (Florian, 14 Dec 2026): the clustering stage is estimated once and kept in this file, so a theme does
# not change cluster from one edition to the next on a few weeks of data. Re-estimate only on purpose:
# python -m syztech.report.thematic --freeze <prices_dir>  (the file written on 14 Dec 2026 = the 24 Nov 2026 clusters).
FROZEN_FILE = Path(__file__).parent / "assets" / "thematic_clusters.csv"


def cluster_stage(prices, prices_dir="data/prices_thematics", universe="data/universe_thematics.csv") -> tuple[pd.DataFrame, dict, tuple]:
    """Clustering stage, estimated on the data: one row per kept line (themes and anchors) with type, cluster id / name,
    stand-alone flag, fine sub-group and market beta; plus the duplicates left out and the weekly window used."""
    info, C, _z, d0, d1 = run_clusters(prices_dir, universe)
    info = info[info.cluster.notna()].copy()
    info["name"] = info.name.map(_title)
    # fine groups (cut 0.55, names confirmed) are kept as the sub-group label
    info["sub"] = ""
    for c, g in info.groupby("cluster"):
        g = g.sort_values("leaf")
        info.loc[g.index, "sub"] = next((NAMES[t] for t in g.index if t in NAMES), "")
    types = pd.read_csv(TYPES_FILE).set_index("ticker").type
    bars = {t: int(prices.series(t).dropna().size) for t in info.index}
    order = list(info.sort_values("leaf").index)
    keep, dropped = dedupe(order, C, bars)
    info["type"] = [types.get(t, THEME) for t in info.index]
    # theme clusters: only the kept lines of type Theme, looser cut; a theme alone in its cluster is "stand-alone"
    th_t = [t for t in order if t in set(keep) and info.type[t] == THEME]
    D = 1 - C.loc[th_t, th_t].to_numpy()
    np.fill_diagonal(D, 0)
    lab, leaves = average_linkage(D, THEME_CUT)
    cid_of, cname_of, single_of, seen = {}, {}, {}, []
    for i in leaves:
        if lab[i] not in seen:
            seen.append(lab[i])
    groups = []
    for c in seen:
        m = [th_t[i] for i in leaves if lab[i] == c]
        nm = next((TOP_NAMES[t] for t in m if t in TOP_NAMES), info.loc[m[0], "name"])
        anchor = next((t for t in m if t in SPLITS), None)
        if anchor:                                      # manual split of one cluster in two
            subs, new_name = SPLITS[anchor]
            out = [t for t in m if info.loc[t, "sub"] in subs]
            m = [t for t in m if t not in out]
            groups.append((nm, m))
            if out:
                groups.append((new_name, out))
        else:
            groups.append((nm, m))
    for k, (nm, m) in enumerate(groups, start=1):
        for t in m:
            cid_of[t], cname_of[t], single_of[t] = k, nm, len(m) == 1
    rows = []
    for t in keep:
        i = info.loc[t]
        is_theme = t in cid_of
        rows.append(dict(ticker=t, name=i["name"], type=i.type, cid=cid_of.get(t, 0), cluster=cname_of.get(t, i.type),
                         single=bool(single_of.get(t, False)), sub=i["sub"] if is_theme else "", beta=float(i.beta)))
    return pd.DataFrame(rows), dropped, (d0, d1)


def freeze(prices_dir="data/prices_thematics", universe="data/universe_thematics.csv", path: Path = FROZEN_FILE) -> pd.DataFrame:
    """Estimate the clustering stage on `prices_dir` and write it to `path` (kept lines in order, duplicates, window)."""
    st, dropped, (d0, d1) = cluster_stage(load_prices(prices_dir), prices_dir, universe)
    st["dups"] = [";".join(dropped.get(t, [])) for t in st.ticker]
    st["window_start"], st["window_end"] = str(d0), str(d1)
    st.to_csv(path, index=False)
    return st


def load_frozen(path: Path = FROZEN_FILE) -> tuple[pd.DataFrame, dict, tuple]:
    st = pd.read_csv(path, dtype={"sub": str, "dups": str}, keep_default_na=False)
    st["single"] = st.single.astype(str).str.lower().eq("true")
    st["cid"] = st.cid.astype(int)
    dropped = {r.ticker: r.dups.split(";") for r in st.itertuples() if r.dups}
    window = (pd.Timestamp(st.window_start.iloc[0]).date(), pd.Timestamp(st.window_end.iloc[0]).date())
    return st.drop(columns=["dups", "window_start", "window_end"]), dropped, window


def build_review(prices_dir="data/prices_thematics", universe="data/universe_thematics.csv", asof=None, frozen=True) -> Review:
    """frozen=True (default): clusters, duplicates and betas from FROZEN_FILE; False: estimated on the data of this run."""
    prices = load_prices(prices_dir)
    if frozen and FROZEN_FILE.exists():
        st, dropped, (d0, d1) = load_frozen()
        missing = [t for t in st.ticker if t not in prices.reports]
        if missing:
            raise ValueError(f"frozen clusters: no prices for {', '.join(missing)}")
    else:
        st, dropped, (d0, d1) = cluster_stage(prices, prices_dir, universe)
    last = {t: prices.series(t).dropna().index[-1] for t in st.ticker}
    asof = pd.Timestamp(asof) if asof else min(last.values())          # last day every line has a close
    bench = prices.series(BENCH).dropna()
    bench = bench[bench.index <= asof]
    rows, series = [], {}
    for i in st.itertuples():
        t = i.ticker
        s = prices.series(t).dropna()
        s = s[s.index <= asof]
        series[t] = s
        r = read(s, bench)
        rows.append(dict(ticker=t, name=i.name, type=i.type, cid=int(i.cid), cluster=i.cluster, single=bool(i.single), sub=i.sub, parent="",
                         beta=float(i.beta), dups=", ".join(x.rsplit(" ", 1)[0] for x in dropped.get(t, [])), **r,
                         **breakouts(s, DAILY)))        # screen filter only (15 Dec 2026): bo* breakout, bd* breakdown
    allrows = pd.DataFrame(rows)
    th = allrows[allrows.type == THEME].copy()
    th["mom_rank"] = pct_rank(th.mom)
    anchors = allrows[allrows.type != THEME].copy()
    anchors["mom_rank"] = pct_rank(anchors.mom)
    crow = []
    for cid, g in th.groupby("cid"):
        comp = composite({t: series[t] for t in g.ticker}) if len(g) > 1 else series[g.ticker.iloc[0]]
        key = f"cluster:{cid}"
        series[key] = comp
        r = read(comp, bench)
        v = g[g.verdict != INSUFFICIENT]
        crow.append(dict(key=key, cid=int(cid), cluster=g.cluster.iloc[0], parent="", single=bool(g.single.iloc[0]), n=len(g), beta=float(g.beta.mean()),
                         n_bull=int((v.verdict == "Bullish").sum()), n_rising=int((v.slope200 == "rising").sum()),
                         n_out=int((g.rel_state == "Outperform").sum()), n_ok=len(v), **r))
    cl = pd.DataFrame(crow)
    cl["mom_rank"] = pct_rank(cl.mom)
    return Review(asof=asof, themes=th, clusters=cl, series=series, bench=bench, dropped=dropped, window=(d0, d1), anchors=anchors)


def shortlist(rv: Review) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Shortlist: Bullish, rising 200-day, Outperform – the best `MAX_PER_CLUSTER` per cluster by momentum score.
    Watch list: Neutral verdict with a rising 200-day and Outperform (same cap)."""
    t = rv.themes
    a = t[(t.verdict == "Bullish") & (t.slope200 == "rising") & (t.rel_state == "Outperform")]
    w = t[t.verdict.astype(str).str.startswith("Neutral") & (t.slope200 == "rising") & (t.rel_state == "Outperform")]
    cap = lambda d: d.sort_values("mom", ascending=False).groupby("cid").head(MAX_PER_CLUSTER).sort_values("mom", ascending=False)
    return cap(a), cap(w)


def momentum_test(rv: Review, prices_dir="data/prices_thematics", step: int = 21) -> dict:
    """Did the ranking separate what followed? Every `step` bars: clusters ranked on the momentum score with the data to
    that day, split in thirds; average relative return against the ACWI over the next 1 and 3 months for the top and
    bottom third. Caveat: the clusters themselves were formed on 2023–26 data."""
    prices = load_prices(prices_dir)
    b = prices.series(BENCH).dropna()
    comps = {}
    for cid, g in rv.themes.groupby("cid"):
        ss = {t: prices.series(t).dropna() for t in g.ticker}
        comps[cid] = composite(ss) if len(ss) > 1 else list(ss.values())[0]
    dates = b.index[b.index <= rv.asof]
    rows = []
    for i in range(300, len(dates) - 21, step):
        d = dates[i]
        sc = {}
        for cid, s in comps.items():
            m = momentum_score(s[s.index <= d], b[b.index <= d])["mom"]
            if m is not None and s.index[-1] >= d:
                sc[cid] = m
        if len(sc) < 9:
            continue
        r = pd.Series(sc).rank(pct=True)
        for h, lab in ((21, "f1"), (63, "f3")):
            if i + h >= len(dates):
                continue
            d1 = dates[i + h]
            fb = b[b.index <= d1].iloc[-1] / b[b.index <= d].iloc[-1]
            for cid in sc:
                s = comps[cid]
                x0, x1 = s[s.index <= d], s[s.index <= d1]
                if len(x1) and x1.index[-1] > d:
                    rows.append(dict(date=d, cid=cid, h=lab, third="top" if r[cid] > 2 / 3 else "bottom" if r[cid] <= 1 / 3 else "middle",
                                     fwd=(x1.iloc[-1] / x0.iloc[-1]) / fb - 1))
    T = pd.DataFrame(rows)
    out = {"dates": int(T.date.nunique()), "first": T.date.min().date(), "last": T.date.max().date()}
    for lab in ("f1", "f3"):
        x = T[T.h == lab]
        by = x.groupby(["date", "third"]).fwd.mean().unstack()
        spread = (by["top"] - by["bottom"]).dropna()
        out[lab] = dict(top=float(by["top"].mean()), middle=float(by["middle"].mean()), bottom=float(by["bottom"].mean()),
                        spread=float(spread.mean()), hit=float((spread > 0).mean()), n=int(len(spread)),
                        t=float(spread.mean() / (spread.std() / np.sqrt(len(spread)))) if spread.std() > 0 else None)
    return out


# Diversification check of a selection (Florian, 14 Dec 2026): what the flagged names have in common once the MSCI ACWI
# move is removed. Same weekly residual returns as the clustering, but on the three years to the edition (not frozen).
FACTORS = {"rates_10y": "US 10-year yield", "dollar": "US dollar", "brent": "Oil", "copper": "Copper", "gold": "Gold",
           "growth_value": "Growth vs value", "small_large": "Small vs large", "nasdaq_spx": "Nasdaq vs S&P 500",
           "semis_spx": "Semis vs S&P 500"}


def diversification_data(lines: list[str], prices_dir="data/prices_thematics", universe="data/universe_thematics.csv") -> dict:
    """For the page: order of the lines, residual correlations (upper triangle, ×100, rounded), each line's factor
    exposures (correlation of its residual with the factor move, ×100) and market beta; the estimation window."""
    info, C, _z, d0, d1 = run_clusters(prices_dir, universe)
    order = [t for t in lines if t in C.index]
    M = C.loc[order, order].to_numpy()
    iu = np.triu_indices(len(order), 1)
    expo = {t: [int(round(100 * float(info.loc[t, k]))) if pd.notna(info.loc[t, k]) else None for k in FACTORS] for t in order}
    beta = {t: round(float(info.loc[t, "beta"]), 2) for t in order}
    return dict(order=order, corr=[int(round(100 * v)) for v in M[iu]], factors=list(FACTORS.values()), expo=expo, beta=beta,
                window=[f"{d0.day} {d0:%B %Y}", f"{d1.day} {d1:%B %Y}"])


def effective_bets(C: np.ndarray) -> float:
    """Number of independent bets in an equal-weight selection: N² / Σ ρ_ij² (participation ratio of the correlation
    matrix). N names that move alone → N; N copies of one exposure → 1."""
    n = len(C)
    return float(n * n / np.sum(np.asarray(C, float) ** 2)) if n else 0.0


if __name__ == "__main__":
    import sys
    if "--freeze" in sys.argv:
        d = sys.argv[sys.argv.index("--freeze") + 1] if len(sys.argv) > sys.argv.index("--freeze") + 1 else "data/prices_thematics"
        st = freeze(d)
        print(f"written: {FROZEN_FILE} – {len(st)} lines, {st[st.cid > 0].cid.nunique()} theme clusters")

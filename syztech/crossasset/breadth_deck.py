"""The five market-breadth charts of the weekly deck (slides 126–130 of the 11 Dec 2026 edition), rebuilt from the
cross-asset archive in house style (Florian, 15 Dec 2026). Each function draws one chart and returns the facts printed
above it on the page – facts and the rule that fired, no interpretation.

  1. NYSE stocks advance–decline line since 2005 (cumulative advancers − decliners), S&P 500 above; index peaks followed
     by a fall of 15% or more marked with the fall and the A–D peak that preceded each; strip of the 200-day slopes.
  2. Sector long-term momentum participation (definition of the sector-rotation framework): weekly closes, 40-week
     average, slope over 13 weeks – share of sectors whose average is rising and share whose average of the line relative
     to the index is rising; the gap is the narrowness. S&P 500 (11 net-return sectors – reproduces the deck's 73% / 27%
     on 11 Dec 2026) and MSCI Europe (its sectors; the deck uses the 20 Stoxx Europe 600 supersectors, not yet in the data).
  3. Volume Demand / Volume Supply since Oct 2021, with the S&P 500 – and the deck's table: S&P 500 price gain a year
     while Demand is above / below Supply (state of the previous session), full history from 1 Jul 2005.
  4. Short-Term Buying Interest since Oct 2021 with its troughs (≤ 70, lowest of ±20 sessions, ≥ 30 sessions apart,
     plus the Mar–Apr 2026 trough), the 68 tradable-low line and the 60 oversold line.
  5. Breadth thrusts since 2005 – Zweig breadth thrust replica: 10-day EMA of the advancing-issues share from ≤ 40 to
     ≥ 61.5 within ten sessions; upside-volume variant on the advancing-volume share at ≥ 61.0; a new washout (≤ 40)
     is needed before the next signal. Reproduces the deck's 20 Zweig thrusts (last 24 Apr 2025); 26 volume thrusts
     against the deck's 25.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

NAVY, ORANGE, MINT, MULB, BLUEB, GREY, RED = "#202945", "#FF6C0E", "#3BAF90", "#AC5D85", "#4B5F80", "#B8BFCC", "#C0392B"
MINT_SOFT, ORANGE_SOFT = "#A8DCCB", "#FFC9A6"
FALL = 0.15                    # index peaks followed by a fall of 15% or more
TROUGH_MARK, TROUGH_SPAN, TROUGH_GAP = 70, 20, 30
FORCED_TROUGHS = [("2026-03-01", "2026-04-15")]
LOW_LINE, OVERSOLD = 68, 60
THRUST_LO, THRUST_HI, THRUST_HI_VOL, THRUST_WIN, THRUST_SPAN = 40, 61.5, 61.0, 10, 10
ST_FROM = "2021-10-01"
FULL_FROM = "2005-01-01"


def _dm(t) -> str:
    return f"{t.day} {t:%B %Y}"


def slope_sign(s: pd.Series, window: int = 200, lag: int = 20) -> pd.Series:
    """+1 / −1: direction of the 200-day average over 20 sessions (sign only, as the deck's strip)."""
    ma = s.rolling(window).mean()
    return np.sign(ma - ma.shift(lag))


def drawdowns(px: pd.Series, fall: float = FALL, look: int = 252) -> list[dict]:
    """Index peaks followed by a fall of `fall` or more: each stretch between two 52-week closing highs (`look`
    sessions) whose lowest close is at least `fall` below the high that opened it – the peak and the deepest fall.
    A stretch still open at the end counts once it reaches `fall`."""
    hi = px == px.rolling(look, min_periods=look).max()
    dates = list(px.index[hi.to_numpy()])
    out = []
    for k, h in enumerate(dates):
        end = dates[k + 1] if k + 1 < len(dates) else None
        seg = px[(px.index > h) & ((px.index < end) if end is not None else True)]
        if len(seg) and seg.min() / px[h] - 1 <= -fall:
            out.append(dict(peak=h, fall=float(seg.min() / px[h] - 1), open=end is None))
    return out


def thrusts(share: pd.Series, hi: float, lo: float = THRUST_LO, win: int = THRUST_WIN, span: int = THRUST_SPAN):
    """(EMA, signal dates): first close of the EMA at or above `hi` within `win` sessions of a reading at or below `lo`;
    the next signal needs a new washout."""
    e = share.ewm(span=span).mean()
    v, idx, ev, last_lo, armed = e.to_numpy(), e.index, [], -10 ** 9, True
    for i in range(len(v)):
        if v[i] <= lo:
            last_lo, armed = i, True
        if armed and v[i] >= hi and i - last_lo <= win:
            ev.append(idx[i])
            armed = False
    return e, ev


def st_troughs(st: pd.Series) -> list:
    v, out = st.to_numpy(), []
    for i in range(TROUGH_SPAN, len(v) - 1):
        if v[i] <= TROUGH_MARK and v[i] == v[max(0, i - TROUGH_SPAN):i + TROUGH_SPAN + 1].min() and (not out or i - out[-1] > TROUGH_GAP):
            out.append(i)
    for a, b in FORCED_TROUGHS:
        w = st[(st.index >= a) & (st.index <= b)]
        if len(w):
            out.append(int(st.index.get_loc(w.idxmin())))
    return [st.index[i] for i in sorted(set(out))]


def regime_table(d: pd.DataFrame, start: str = "2005-07-01") -> dict:
    """S&P 500 price gain a year (geometric, 252 sessions) while Volume Demand is above / below Supply on the previous
    session, and the share of time in each state; buy and hold over the same sessions."""
    r = np.log(d.px).diff()
    state = (d.VD > d.VS).shift(1)
    w = d.index >= pd.Timestamp(start)
    r, state = r[w].iloc[1:], state[w].iloc[1:]
    ann = lambda x: float(np.exp(x.mean() * 252) - 1)
    return dict(above=ann(r[state == True]), below=ann(r[state == False]), t_above=float((state == True).mean()),
                t_below=float((state == False).mean()), bh=ann(r), start=_dm(r.index[0]), end=_dm(r.index[-1]))


def _log_price_axis(ax, s: pd.Series):
    import matplotlib.ticker as mt
    lo, hi = float(s.min()), float(s.max())
    ticks = [v for v in (500, 700, 1000, 1500, 2000, 3000, 4000, 5000, 6000, 8000, 10000, 15000) if lo * 0.85 <= v <= hi * 1.15]
    ax.yaxis.set_major_locator(mt.FixedLocator(ticks)); ax.yaxis.set_minor_locator(mt.NullLocator())
    ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:,.0f}"))


def _year_axis(ax, idx):
    import matplotlib.dates as mdates
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


def ad_chart(plt, style, save, d: pd.DataFrame, out: Path) -> dict:
    ad_all = (d.adv - d.dec).cumsum() / 1000      # thousands, cumulated from the first session of the data (Jul 2004)
    ma_all = ad_all.rolling(200).mean()
    full = d[d.index >= FULL_FROM]
    ad, ma = ad_all[ad_all.index >= FULL_FROM], ma_all[ma_all.index >= FULL_FROM]
    sa, sp = slope_sign(ad_all)[ad.index], slope_sign(d.px)[full.index]
    dds = drawdowns(full.px)
    fig = plt.figure(figsize=(12, 7.6))
    gs = fig.add_gridspec(3, 1, height_ratios=[1.25, 1.0, 0.22], hspace=0.08)
    a1, a2, a3 = fig.add_subplot(gs[0]), fig.add_subplot(gs[1]), fig.add_subplot(gs[2])
    falling = (sa < 0).to_numpy()
    for ax in (a1, a2):
        ax.fill_between(ad.index, 0, 1, where=falling, transform=ax.get_xaxis_transform(), color=ORANGE, alpha=0.08, lw=0, step="post")
    a1.plot(full.index, full.px, color=NAVY, lw=1.0); a1.plot(full.index, full.MA200, color=GREY, lw=0.9)
    a1.set_yscale("log")
    a1.text(0.01, 0.95, f"S&P 500  ({full.px.iloc[-1]:,.2f})", transform=a1.transAxes, color=NAVY, fontweight="bold", va="top")
    a1.text(0.30, 0.95, f"200-day average  ({full.MA200.iloc[-1]:,.2f})", transform=a1.transAxes, color="#8A93A6", fontweight="bold", va="top")
    peaks_ad = []
    for e in dds:
        p = e["peak"]
        a1.scatter([p], [full.px[p] * 1.06], marker="v", color=RED, s=42, zorder=5)
        a1.annotate(f"{e['fall'] * 100:.0f}%".replace("-", "–"), (p, full.px[p] * 1.12), ha="center", fontsize=8, color=RED, fontweight="bold")
        w = ad[(ad.index <= p) & (ad.index >= p - pd.Timedelta(days=365))]
        if len(w):
            peaks_ad.append(w.idxmax())
    a2.plot(ad.index, ad, color=BLUEB, lw=1.1); a2.plot(ma.index, ma, color=ORANGE, lw=1.1)
    a2.scatter(peaks_ad, ad[peaks_ad], s=60, facecolors="none", edgecolors=RED, lw=1.4, zorder=5)
    a2.text(0.01, 0.95, f"NYSE stocks advance–decline line  ({ad.iloc[-1]:,.0f}k)", transform=a2.transAxes, color=BLUEB, fontweight="bold", va="top")
    a2.text(0.36, 0.95, f"200-day average  ({ma.iloc[-1]:,.0f}k)", transform=a2.transAxes, color=ORANGE, fontweight="bold", va="top")
    a2.text(0.99, 0.05, "Red markers: index peaks followed by a fall of 15% or more, and the advance–decline peak that preceded each",
            transform=a2.transAxes, ha="right", fontsize=8, color=RED)
    for row, (s, c_up, c_dn) in enumerate(((sa, MINT, ORANGE), (sp, MINT_SOFT, ORANGE_SOFT))):
        y0 = 1 - row
        a3.fill_between(s.index, y0, y0 + 0.9, where=(s > 0).to_numpy(), color=c_up, lw=0, step="post")
        a3.fill_between(s.index, y0, y0 + 0.9, where=(s < 0).to_numpy(), color=c_dn, lw=0, step="post")
    a3.set_yticks([1.45, 0.45]); a3.set_yticklabels(["A–D line", "S&P 500"], fontsize=8.5); a3.set_ylim(0, 1.95)
    a3.text(0.99, -0.55, "Slope of the 200-day average: green rising, orange falling", transform=a3.transAxes, ha="right", fontsize=8, color="#5A6A88")
    for ax in (a1, a2, a3):
        style(ax); ax.set_xlim(ad.index[0], ad.index[-1])
    import matplotlib.ticker as mt
    _log_price_axis(a1, full.px)
    a2.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:,.0f}k"))
    for ax in (a1, a2):
        ax.tick_params(labelbottom=False)
    a3.spines[["left", "bottom"]].set_visible(False); a3.tick_params(length=0); a3.grid(False)
    _year_axis(a3, ad.index)
    # facts
    below = ad < ma
    since = None
    if below.iloc[-1]:
        ch = below.ne(below.shift()).cumsum()
        since = below[ch == ch.iloc[-1]].index[0]
    turn = sa.ne(sa.shift()) & sa.notna() & sa.shift().notna()
    last_turn = sa.index[turn.to_numpy()][-1] if turn.any() else None
    if last_turn is not None:
        a1.text(0.99, 0.12, f"200-day average of the A–D line turned {'down' if sa.iloc[-1] < 0 else 'up'} on {_dm(last_turn)}",
                transform=a1.transAxes, ha="right", fontsize=9, color=ORANGE if sa.iloc[-1] < 0 else MINT, fontweight="bold")
    p = save(fig, out / "br_ad.jpg")
    facts = [f"A–D line {ad.iloc[-1]:,.0f}k, {'below' if below.iloc[-1] else 'above'} its 200-day average ({ma.iloc[-1]:,.0f}k)"
             + (f" since {_dm(since)}" if since is not None else ""),
             f"200-day average of the A–D line {'falling' if sa.iloc[-1] < 0 else 'rising'}" + (f" since {_dm(last_turn)}" if last_turn is not None else ""),
             f"S&P 500 {'above' if full.px.iloc[-1] > full.MA200.iloc[-1] else 'below'} its 200-day average, which is {'rising' if sp.iloc[-1] > 0 else 'falling'}"]
    return dict(img=f"charts/{p.name}", facts=facts)


def participation_chart(plt, style, save, groups: list[tuple[str, pd.Series, dict[str, pd.Series]]], out: Path) -> dict:
    """groups: (title, index series, {sector: series}); weekly (Friday) readings since 2021."""
    fig, axs = plt.subplots(len(groups), 1, figsize=(12, 4.0 * len(groups)), squeeze=False)
    facts = []
    for ax, (title, idx, secs) in zip(axs[:, 0], groups):
        rising, beat = {}, {}
        bw = idx.resample("W-FRI").last()
        for nm, s in secs.items():
            # long-term momentum of the sector-rotation framework: weekly closes, 40-week average, slope over 13 weeks
            w = s.resample("W-FRI").last()
            ma = w.rolling(40).mean()
            sl = ma / ma.shift(13) - 1
            rising[nm] = (sl > 0).astype(float).where(sl.notna())          # absolute uptrend
            rs = (w / bw).dropna()
            rma = rs.rolling(40).mean()
            rsl = rma / rma.shift(13) - 1
            beat[nm] = (rsl > 0).astype(float).where(rsl.notna())          # rising relative trend: beating the index
        R = pd.DataFrame(rising).dropna(how="all")
        Bt = pd.DataFrame(beat).dropna(how="all")
        R, Bt = R[R.index >= "2021-01-01"], Bt[Bt.index >= "2021-01-01"]
        r, b = R.mean(axis=1) * 100, Bt.mean(axis=1) * 100
        r, b = r.align(b, join="inner")
        ax.fill_between(r.index, r, b, where=(r >= b).to_numpy(), color=ORANGE, alpha=0.13, lw=0, interpolate=True)
        ax.fill_between(r.index, r, b, where=(r < b).to_numpy(), color=MULB, alpha=0.15, lw=0, interpolate=True)
        ax.plot(r.index, r, color=NAVY, lw=1.5, label="Rising (absolute)")
        ax.plot(b.index, b, color=ORANGE, lw=1.5, label="Beating the index")
        ax.axhline(50, color=GREY, lw=0.8, ls="--"); ax.set_ylim(0, 105); ax.set_ylabel("% of sectors", fontsize=9)
        gap = r.iloc[-1] - b.iloc[-1]
        ax.set_title(title, loc="left", fontsize=12, color=NAVY, fontweight="bold")
        line = f"{r.iloc[-1]:.0f}% rising, {b.iloc[-1]:.0f}% beating the index – narrowness gap {'+' if gap >= 0 else '–'}{abs(gap):.0f} points"
        ax.text(0.01, 0.97, line, transform=ax.transAxes, fontsize=9.5, color=ORANGE, fontweight="bold", va="top")
        ax.legend(frameon=False, fontsize=8.5, loc="center left", bbox_to_anchor=(1.0, 0.5))
        style(ax)
        facts.append(f"{title}: {line} ({len(secs)} sectors)")
    fig.tight_layout(rect=(0, .03, 1, 1))
    p = save(fig, out / "br_part.jpg")
    return dict(img=f"charts/{p.name}", facts=facts)


def vd_chart(plt, style, save, d: pd.DataFrame, out: Path) -> dict:
    w = d[d.index >= ST_FROM]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 7.2), sharex=True, gridspec_kw=dict(height_ratios=[1.15, 1], hspace=0.06))
    a1.plot(w.index, w.px, color=NAVY, lw=1.0)
    a1.text(0.01, 0.95, f"S&P 500  ({w.px.iloc[-1]:,.2f})", transform=a1.transAxes, color=NAVY, fontweight="bold", va="top")
    a2.fill_between(w.index, w.VD, w.VS, where=(w.VD >= w.VS).to_numpy(), color=BLUEB, alpha=0.12, lw=0, interpolate=True)
    a2.fill_between(w.index, w.VD, w.VS, where=(w.VD < w.VS).to_numpy(), color=ORANGE, alpha=0.12, lw=0, interpolate=True)
    a2.plot(w.index, w.VD, color=BLUEB, lw=1.3, label=f"Volume Demand  ({w.VD.iloc[-1]:.1f}%)")
    a2.plot(w.index, w.VS, color=ORANGE, lw=1.2, ls="--", label=f"Volume Supply  ({w.VS.iloc[-1]:.1f}%)")
    a2.axhline(50, color=GREY, lw=0.8); a2.legend(frameon=False, fontsize=8.5, loc="upper left")
    for ax in (a1, a2):
        style(ax)
    import matplotlib.dates as mdates
    a2.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10])); a2.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    p = save(fig, out / "br_vd.jpg")
    t = regime_table(d)
    lead = "Sellers" if w.VS.iloc[-1] > w.VD.iloc[-1] else "Buyers"
    st = (w.VD > w.VS)
    ch = st.ne(st.shift()).cumsum()
    since = st[ch == ch.iloc[-1]].index[0]
    gap = (w.px.iloc[-1] / w.MA200.iloc[-1] - 1) * 100
    facts = [f"{lead} hold the majority of NYSE volume: Supply {w.VS.iloc[-1]:.1f} vs Demand {w.VD.iloc[-1]:.1f}, since {_dm(since)}",
             f"S&P 500 {'+' if gap >= 0 else '–'}{abs(gap):.1f}% against its 200-day average"]
    return dict(img=f"charts/{p.name}", facts=facts, table=t)


def st_chart(plt, style, save, d: pd.DataFrame, out: Path) -> dict:
    w = d[d.index >= ST_FROM]
    tr = st_troughs(w.ST)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 7.4), sharex=True, gridspec_kw=dict(height_ratios=[1.3, 1], hspace=0.06))
    a1.plot(w.index, w.px, color=NAVY, lw=1.1); a1.plot(w.index, w.MA200, color=ORANGE, lw=1.1)
    a1.text(0.01, 0.95, f"S&P 500  ({w.px.iloc[-1]:,.2f})", transform=a1.transAxes, color=NAVY, fontweight="bold", va="top")
    a1.text(0.40, 0.95, f"200-day average  ({w.MA200.iloc[-1]:,.2f})", transform=a1.transAxes, color=ORANGE, fontweight="bold", va="top")
    a2.plot(w.index, w.ST, color=NAVY, lw=1.0)
    a2.axhline(OVERSOLD, color=RED, lw=1.0); a2.axhline(LOW_LINE, color=ORANGE, lw=1.0, ls=(0, (2, 2)))
    a2.text(0.99, 0.30, f"Tradable-low line  {LOW_LINE}", transform=a2.transAxes, color=ORANGE, fontsize=8, ha="right")
    a2.text(0.99, 0.19, f"Oversold  {OVERSOLD}", transform=a2.transAxes, color=RED, fontsize=8, ha="right")
    a2.text(0.01, 0.95, f"NYSE Short-Term Buying Interest, Syz replica  ({w.ST.iloc[-1]:.0f})", transform=a2.transAxes, color=NAVY, fontweight="bold", va="top")
    for t in tr:
        for ax in (a1, a2):
            ax.axvline(t, color=RED, lw=1.0, ls=(0, (1, 2)))
        a2.annotate(f"{w.ST[t]:.0f}", (t, w.ST[t]), xytext=(0, -11), textcoords="offset points", ha="center", fontsize=7.5, color=RED)
    a2.scatter([w.index[-1]], [w.ST.iloc[-1]], s=220, facecolors="none", edgecolors=MINT, lw=1.8, zorder=5)
    a2.set_ylim(45, 112)
    for ax in (a1, a2):
        style(ax)
    import matplotlib.dates as mdates
    a2.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[4, 10])); a2.xaxis.set_major_formatter(mdates.DateFormatter("%m/%y"))
    p = save(fig, out / "br_st.jpg")
    last = tr[-1] if tr else None
    wk = w.ST[w.index <= w.index[-1] - pd.Timedelta(days=7)]
    facts = [f"Short-Term Buying Interest {w.ST.iloc[-1]:.0f}" + (f", {w.ST.iloc[-1] - wk.iloc[-1]:+.0f} on the week".replace("-", "–") if len(wk) else ""),
             (f"Latest trough {w.ST[last]:.0f} on {_dm(last)}; {w.ST.iloc[-1] - w.ST[last]:+.0f} points since".replace("-", "–") if last is not None else "No trough at or below 70 since Oct 2021"),
             f"Lines: {LOW_LINE} tradable low, {OVERSOLD} oversold"]
    return dict(img=f"charts/{p.name}", facts=facts, troughs=[[f"{t:%Y-%m-%d}", int(w.ST[t])] for t in tr])


def thrust_chart(plt, style, save, d: pd.DataFrame, out: Path) -> dict:
    w = d[d.index >= FULL_FROM]
    adv = d.adv / (d.adv + d.dec) * 100
    up = d.upvol / (d.upvol + d.dnvol) * 100
    ea, za = thrusts(adv, THRUST_HI)
    eu, va = thrusts(up, THRUST_HI_VOL)
    za, va = [t for t in za if t >= w.index[0]], [t for t in va if t >= w.index[0]]
    ea, eu = ea[ea.index >= w.index[0]], eu[eu.index >= w.index[0]]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 7.4), sharex=True, gridspec_kw=dict(height_ratios=[1.3, 1], hspace=0.06))
    a1.plot(w.index, w.px, color=NAVY, lw=1.0); a1.plot(w.index, w.MA200, color=GREY, lw=0.9); a1.set_yscale("log")
    a1.scatter(za, w.px[za] * 0.93, marker="^", color=MINT, s=55, zorder=5, label=f"Zweig breadth thrust, replica ({len(za)})")
    a1.scatter(va, w.px[va] * 0.88, marker="^", facecolors="none", edgecolors=BLUEB, s=48, lw=1.2, zorder=5, label=f"Upside-volume thrust, replica ({len(va)})")
    a1.legend(frameon=False, fontsize=8.5, loc="lower right")
    a1.text(0.01, 0.95, f"S&P 500  ({w.px.iloc[-1]:,.2f})", transform=a1.transAxes, color=NAVY, fontweight="bold", va="top")
    a2.plot(eu.index, eu, color=ORANGE, lw=0.6, label=f"10-day EMA, upside volume share ({eu.iloc[-1]:.1f}%)")
    a2.plot(ea.index, ea, color=NAVY, lw=0.7, label=f"10-day EMA, advancing issues share ({ea.iloc[-1]:.1f}%)")
    a2.axhline(THRUST_HI, color=MINT, lw=1.0, ls="--"); a2.axhline(THRUST_LO, color=RED, lw=1.0, ls="--")
    a2.text(0.99, 0.80, f"Thrust line {THRUST_HI}", transform=a2.transAxes, color=MINT, fontsize=8.5, ha="right", fontweight="bold")
    a2.text(0.99, 0.12, f"Washout line {THRUST_LO}", transform=a2.transAxes, color=RED, fontsize=8.5, ha="right", fontweight="bold")
    a2.legend(frameon=False, fontsize=8.5, loc="upper left", ncol=2)
    for ax in (a1, a2):
        style(ax)
    _log_price_axis(a1, w.px)
    a2.set_xlim(w.index[0], w.index[-1])
    _year_axis(a2, w.index)
    p = save(fig, out / "br_thrust.jpg")
    wash = bool((ea.iloc[-THRUST_WIN:] <= THRUST_LO).any())
    facts = [f"Zweig breadth thrusts since 2005: {len(za)}, the last on {_dm(za[-1])}" if za else "No Zweig breadth thrust since 2005",
             f"Upside-volume thrusts: {len(va)}, the last on {_dm(va[-1])}" if va else "No upside-volume thrust since 2005",
             (f"Washout in the last ten sessions – a thrust needs the 10-day advancing share at {THRUST_HI}% (now {ea.iloc[-1]:.1f}%)" if wash
              else f"No washout in the last ten sessions (10-day advancing share {ea.iloc[-1]:.1f}% vs {THRUST_HI}% needed)")]
    return dict(img=f"charts/{p.name}", facts=facts, zweig=[f"{t:%Y-%m-%d}" for t in za], volume=[f"{t:%Y-%m-%d}" for t in va])

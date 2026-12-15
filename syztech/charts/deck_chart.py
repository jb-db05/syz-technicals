"""Publication chart for the Syz decks (16:9): one instrument, one message.

Close, 50- and 200-day averages, drawn levels with their values printed on the axis,
optional trendlines (two anchor points each), optional relative-strength panel, and the
published verdict as the badge. Trading-day axis, log scale, 5 years.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import FuncFormatter, MaxNLocator, NullLocator

from ..fmt import num
from ..indicators.bands import max_prior, min_prior
from ..indicators.ma import sma
from ..indicators.rs import relative_strength
from .syz_style import (RS_FALLING, RS_RISING, AMBER, BADGE_H, BADGE_W, BLUEBERRY, GREY, MINT, MULBERRY, NAVY, ORANGE, SOURCE_LINE,
                        draw_verdict_badge, register_fonts)

BARS_5Y = 5 * 252
MA50_BLUE = "#2F6FDE"
PAGES = {"16x9": (13.333, 7.5), "a4": (10.65, 7.45)}   # a4: fills an A4 landscape slide, logo and page number kept clear     # agreed 8 Nov 2026 (outside the Syz palette)
BADGE_TOP = 0.20                  # inches from the top of the page to the top of the verdict badge


@dataclass
class Trendline:
    start: tuple[str, float]      # (date, price)
    end: tuple[str, float]
    label: str = "Trendline"


def _pos(index: pd.DatetimeIndex, d) -> float:
    return float(index.searchsorted(pd.Timestamp(d)))


def _axis_tag(tags, y, text, fc, fg="white", prio=1):
    """Queue a value tag for the right-hand axis (drawn later, spaced so none hides another)."""
    tags.append(dict(y=float(y), text=text, fc=fc, fg=fg, prio=prio))


def _draw_tags(ax, tags, min_gap_pt=19):
    """Place tags at their values; push apart vertically so every value stays readable."""
    if not tags:
        return
    min_gap_px = min_gap_pt * ax.figure.dpi / 72
    to_px = ax.transData.transform
    for tg in tags:
        tg["px"] = to_px((0, tg["y"]))[1]
    tags.sort(key=lambda tg: tg["px"])
    pos = [tg["px"] for tg in tags]
    for _ in range(50):                      # relax overlaps symmetrically
        moved = False
        for i in range(1, len(pos)):
            gap = pos[i] - pos[i - 1]
            if gap < min_gap_px:
                d = (min_gap_px - gap) / 2
                pos[i - 1] -= d; pos[i] += d; moved = True
        if not moved:
            break
    for tg, p in zip(tags, pos):
        dy = (p - tg["px"]) * 72 / ax.figure.dpi
        ax.annotate(tg["text"], xy=(1.0, tg["y"]), xycoords=("axes fraction", "data"), xytext=(8, dy),
                    textcoords="offset points", va="center", ha="left", fontsize=9, color=tg["fg"], fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.28,rounding_size=0.25", fc=tg["fc"], ec="none"), zorder=6,
                    annotation_clip=False,
                    arrowprops=dict(arrowstyle="-", color=tg["fc"], lw=1, shrinkA=0, shrinkB=0) if abs(dy) > 1 else None)


def deck_chart(close: pd.Series, row: dict, out: str | Path, *, badge: str | None, badge_kind: str = "published",
               trendlines: list[Trendline] | None = None, benchmark: pd.Series | None = None,
               benchmark_name: str | None = None, ma50_colour: str = MA50_BLUE, show_52w: bool = False,
               show_band100: bool = True, page: str = "16x9", breadth: pd.DataFrame | None = None,
               breadth_label: str = "constituents", lists: list[str] | None = None,
               breaks: list[dict] | None = None) -> Path:
    family = register_fonts()
    plt.rcParams.update({"font.family": [family, "DejaVu Sans"], "font.size": 10, "axes.edgecolor": GREY,
                         "xtick.color": NAVY, "ytick.color": NAVY})
    dec = int(row.get("decimals") or 1)
    ma50, ma200 = sma(close, 50), sma(close, 200)
    n = len(close)
    start = int(close.index.searchsorted(close.index[-1] - pd.DateOffset(years=5)))   # 5 calendar years
    idx = close.index[start:]
    x = np.arange(n - start)
    sl = slice(start, n)
    tags: list[dict] = []

    FW, FH = PAGES[page]
    fig = plt.figure(figsize=(FW, FH), dpi=170 if page == "a4" else 150, facecolor="white")
    fr = lambda x, y, w, h: [x / FW, y / FH, w / FW, h / FH]          # inches → figure fractions
    has_rs = benchmark is not None
    LEFT, RIGHT_GAP, TOP_GAP = (0.55, 1.40, 1.12) if page == "a4" else (0.62, 1.55, 1.30)   # y labels, value tags, title block
    plot_w = FW - LEFT - RIGHT_GAP
    has_br = breadth is not None
    if has_br:                                    # price, relative strength, breadth: three panels
        br_bottom, panel = 0.62, 1.00
        rs_bottom = br_bottom + panel + 0.38
        main_bottom = (rs_bottom + panel + 0.38) if has_rs else rs_bottom
    else:
        rs_bottom, panel = 0.50, 1.40
        main_bottom = 2.30 if has_rs else 0.50
    ax = fig.add_axes(fr(LEFT, main_bottom, plot_w, FH - TOP_GAP - main_bottom))
    if has_rs:
        rx = fig.add_axes(fr(LEFT, rs_bottom, plot_w, panel), sharex=ax)
    if has_br:
        bxa = fig.add_axes(fr(LEFT, br_bottom, plot_w, panel), sharex=ax)

    # price and averages
    ax.plot(x, close.iloc[sl], color=NAVY, lw=1.2, label="Close", zorder=3)
    ax.plot(x, ma50.iloc[sl], color=ma50_colour, lw=1.3, label="50-day MA", zorder=2)
    ax.plot(x, ma200.iloc[sl], color=ORANGE, lw=2.0, label="200-day MA", zorder=2)

    # drawn horizontal levels, value printed on the axis
    for key, colour in (("support", BLUEBERRY), ("resistance", BLUEBERRY)):
        v = row.get(key)
        origin = row.get(f"{key}_origin")
        is52 = isinstance(origin, str) and origin.startswith(("52w", "swing"))
        kind = "swing" if isinstance(origin, str) and origin.startswith("swing") else "52w"
        if show_52w and is52:
            continue                              # already shown by the 52-week range
        if v is not None and not pd.isna(v):
            if is52:                              # computed level: grey, labelled, so it is never mistaken for a drawn line
                ax.axhline(v, color="#8A93A6", lw=1.0, ls=(0, (2, 3)), zorder=1)
                _axis_tag(tags, v, f"{kind} {'low' if key == 'support' else 'high'} {num(v, dec)}", "#E4E7EE", fg=NAVY)
            else:
                ax.axhline(v, color=colour, lw=1.2, ls=(0, (6, 4)), zorder=1)
                _axis_tag(tags, v, num(v, dec), "#79D6FF", fg=NAVY)

    # broken levels of the breakout screen (Florian, 15 Dec 2026): dashed Mint (breakout) / Mulberry (breakdown) from the
    # level's first touch to the last close; `breaks` = [{"level", "d0" (first touch, YYYY-MM-DD), "up" (bool)}]
    for b in breaks or []:
        lv = b.get("level")
        if lv is None or pd.isna(lv):
            continue
        col = "#3BAF90" if b.get("up") else "#AC5D85"
        i0 = max(int(close.index.searchsorted(pd.Timestamp(b.get("d0") or close.index[start]))) - start, 0)
        ax.plot([x[min(i0, len(x) - 1)], x[-1]], [lv, lv], color=col, lw=1.4, ls=(0, (5, 3)), zorder=2)
        _axis_tag(tags, lv, f"{'breakout' if b.get('up') else 'breakdown'} {num(lv, dec)}", col, fg="#FFFFFF")

    # 100-day high / low band (prior 100 closes, as in the engine), today's values tagged
    if show_band100:
        hi100, lo100 = max_prior(close, 100), min_prior(close, 100)
        ax.fill_between(x, lo100.iloc[sl], hi100.iloc[sl], color=BLUEBERRY, alpha=0.08, lw=0, zorder=0,
                        step=None, label="100-day high / low band")
        ax.plot(x, hi100.iloc[sl], color=BLUEBERRY, lw=0.6, alpha=0.45, zorder=0)
        ax.plot(x, lo100.iloc[sl], color=BLUEBERRY, lw=0.6, alpha=0.45, zorder=0)
        for v, lab in ((hi100.iloc[-1], "100d high"), (lo100.iloc[-1], "100d low")):
            if pd.notna(v):
                _axis_tag(tags, v, f"{lab} {num(v, dec)}", "#E4E7EE", fg=NAVY)

    # 52-week range: band over the last 52 weeks, high and low tagged
    if show_52w:
        w0 = int(close.index.searchsorted(close.index[-1] - pd.Timedelta(weeks=52)))
        win = close.iloc[w0:]
        hi52, lo52 = float(win.max()), float(win.min())
        xa = max(w0 - start, 0)
        ax.fill_between([xa, x[-1]], lo52, hi52, color=GREY, alpha=0.16, lw=0, zorder=0, label="52-week range")
        for v, lab in ((hi52, "52w high"), (lo52, "52w low")):
            ax.plot([xa, x[-1]], [v, v], color="#8A93A6", lw=1.0, ls=(0, (1.5, 2.5)), zorder=1)
            _axis_tag(tags, v, f"{lab} {num(v, dec)}", "#E4E7EE", fg=NAVY)

    # breakout / breakdown level (screen filter, `trend.breakout`): dashed Mint / Mulberry from its first touch
    for bk in breaks or []:
        v, up = float(bk["level"]), bool(bk["up"])
        colour = MINT if up else MULBERRY
        xa = max(int(close.index.searchsorted(pd.Timestamp(bk["first"]))) - start, 0)
        ax.plot([xa, x[-1]], [v, v], color=colour, lw=1.4, ls=(0, (6, 3)), zorder=2,
                label=None if page == "a4" else "Breakout level" if up else "Breakdown level")   # a4: a fifth entry wraps the legend onto the subtitle
        _axis_tag(tags, v, f"{'breakout' if up else 'breakdown'} {num(v, dec)}", colour)

    # scale fixed from price, averages, levels and bands – trendlines never stretch it
    window = close.iloc[sl]
    use_log = bool((window > 0).all())
    ax.set_yscale("log" if use_log else "linear")
    ax.relim(); ax.autoscale_view()
    ylo, yhi = ax.get_ylim()

    # trendlines: straight on the chart's scale, extended to the right edge, clipped to the price range
    for tl in trendlines or []:
        p0, p1 = _pos(close.index, tl.start[0]) - start, _pos(close.index, tl.end[0]) - start
        f, g = (np.log, np.exp) if use_log else (lambda v: v, lambda v: v)
        y0, y1 = f(tl.start[1]), f(tl.end[1])
        xs = np.linspace(max(p0, 0), x[-1], 200)
        ys = g(y0 + (y1 - y0) * (xs - p0) / (p1 - p0))
        ax.plot(xs, ys, color=BLUEBERRY, lw=1.2, ls=(0, (6, 4)), zorder=1, clip_on=True)
        if ylo <= ys[-1] <= yhi:
            _axis_tag(tags, ys[-1], num(ys[-1], dec), "#79D6FF", fg=NAVY)
    ax.set_ylim(ylo, yhi)

    # last price, 200-day tags
    _axis_tag(tags, close.iloc[-1], num(close.iloc[-1], dec), NAVY)
    _axis_tag(tags, ma200.iloc[-1], num(ma200.iloc[-1], dec), ORANGE)

    lo, hi = ax.get_ylim()
    ticks = [v for v in MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]).tick_values(lo, hi) if lo <= v <= hi and (v > 0 or not use_log)]
    ax.set_yticks(ticks)
    ax.set_ylim(lo, hi)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: num(v, dec if hi < 1000 else 0)))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.tick_left()
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color=GREY, alpha=0.35, lw=0.6)
    ax.set_xlim(0, x[-1] + 1)
    yr = [i for i in range(1, len(idx)) if idx[i].year != idx[i - 1].year]
    ax.set_xticks(yr)
    ax.set_xticklabels([str(idx[i].year) for i in yr])
    n_leg = len(ax.get_legend_handles_labels()[1])
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), frameon=False, fontsize=9 if n_leg <= 4 else 8.5,
              ncol=max(4, min(n_leg, 5)), labelcolor=NAVY, borderaxespad=0.2, columnspacing=2.0 if n_leg <= 4 else 1.2)

    if has_rs:
        rs = relative_strength(close, benchmark).reindex(close.index)
        rs_ma = sma(rs.dropna(), 200).reindex(close.index)
        base = rs.iloc[start:].dropna().iloc[0]
        rs, rs_ma = rs / base * 100, rs_ma / base * 100      # rebased: 100 at the start of the chart
        # the RS line takes the colour of its 200-day average's direction (20-day change): rising blue, falling red
        chg = (rs_ma / rs_ma.shift(20) - 1).iloc[sl].to_numpy()
        yv = rs.iloc[sl].to_numpy(dtype=float)
        col = np.where(np.isnan(chg), 0, np.where(chg > 0, 1, np.where(chg < 0, -1, 0)))
        for state, colour in ((0, GREY), (1, RS_RISING), (-1, RS_FALLING)):
            m = col[1:] == state                      # a segment takes the state of the bar it ends on
            seg = np.full(len(yv), np.nan)
            seg[1:][m] = yv[1:][m]
            seg[:-1][m] = yv[:-1][m]
            rx.plot(x, seg, color=colour, lw=1.2, solid_capstyle="round")
        rx.plot(x, rs_ma.iloc[sl], color=NAVY, lw=1.0, alpha=0.55)
        rx.set_ylabel("")
        rx.yaxis.set_major_locator(plt.MaxNLocator(3))
        rx.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
        rx.axhline(100, color=GREY, lw=0.8, ls=":")
        for s in ("top", "right"):
            rx.spines[s].set_visible(False)
        rx.grid(axis="y", color=GREY, alpha=0.35, lw=0.6)
        rx.text(0.0, 1.08, f"Relative strength vs {benchmark_name}, rebased to 100 – blue: its 200-day average rising, red: falling (thin line: the 200-day)", transform=rx.transAxes,
                fontsize=9, color=NAVY, fontweight="bold")
        plt.setp(ax.get_xticklabels(), visible=False)
        rx.set_xticks(yr)
        rx.set_xticklabels([str(idx[i].year) for i in yr])

    if has_br:
        b = breadth.reindex(idx)
        bxa.fill_between(x, 0, b["rising"].values, color=MINT, alpha=0.18, lw=0)
        bxa.plot(x, b["rising"].values, color=MINT, lw=1.3, label="200-day average rising (uptrend)")
        bxa.plot(x, b["above"].values, color=BLUEBERRY, lw=0.9, alpha=0.85, label="above the 200-day average")
        bxa.set_ylim(0, 100)
        bxa.set_yticks([0, 50, 100])
        bxa.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
        for lv in (20, 80):
            bxa.axhline(lv, color=GREY, lw=0.7, ls=":")
        bxa.axhline(50, color=GREY, lw=0.8)
        for s_ in ("top", "right"):
            bxa.spines[s_].set_visible(False)
        last = b.dropna(subset=["rising"])
        if len(last):
            v = float(last["rising"].iloc[-1])
            bxa.annotate(f"{v:.0f}%", xy=(x[-1], v), xytext=(6, 0), textcoords="offset points", va="center", fontsize=8.5,
                         color="white", fontweight="bold", annotation_clip=False,
                         bbox=dict(boxstyle="round,pad=0.25", fc=MINT, ec="none"))
        bxa.text(0.0, 1.08, f"% of {breadth_label} in an uptrend (green: 200-day average rising; blue: above it)",
                 transform=bxa.transAxes, fontsize=9, color=NAVY, fontweight="bold")
        for a_ in ([ax, rx] if has_rs else [ax]):
            plt.setp(a_.get_xticklabels(), visible=False)
        bxa.set_xticks(yr)
        bxa.set_xticklabels([str(idx[i].year) for i in yr])

    # title block
    TY = (0.40, 0.66, 0.74) if page == "a4" else (0.50, 0.80, 0.90)          # title, subtitle, accent line (inches from top)
    title = fig.text(LEFT / FW, (FH - TY[0]) / FH, row["name"], fontsize=22, fontweight="bold", color=NAVY)
    rend = fig.canvas.get_renderer()
    size = 22
    lists = [l for l in (lists or []) if l]
    LW = (1.45 if page == "a4" else 1.95) if lists else 0.0              # width of the Syz list tags left of the badge
    while size > 13 and title.get_window_extent(rend).x1 > (FW - BADGE_W - 0.35 - LW) / FW * fig.bbox.width:   # clear of badge and tags
        size -= 1
        title.set_fontsize(size)
    fig.text(LEFT / FW, (FH - TY[1]) / FH, f"{row['ticker']}  |  daily close, {'log' if use_log else 'linear'} scale, 5 years",
             fontsize=10.5, color=BLUEBERRY)
    fig.add_artist(plt.Line2D([LEFT / FW, (LEFT + 0.9) / FW], [(FH - TY[2]) / FH] * 2, color=ORANGE, lw=3, transform=fig.transFigure))

    # verdict badge top-right: the reference badge only (syz_style.draw_verdict_badge)
    badge_drawn = False
    if badge:
        badge_drawn = draw_verdict_badge(fig, badge, FW - BADGE_W - 0.05, FH - BADGE_TOP - BADGE_H)
        if badge_drawn and badge_kind == "mechanical":     # plain caption, not part of the badge
            fig.text(FW - 0.05, FH - BADGE_TOP - BADGE_H - 0.05, "Rules-based reading", ha="right", va="top",
                     fontsize=7.5, color=BLUEBERRY, transform=fig.dpi_scale_trans)

    # Syz list membership, top-right next to the badge (display only)
    if lists:
        n_ = len(lists)
        ph, gap = 0.24, 0.04
        top = FH - BADGE_TOP - BADGE_H / 2 + (n_ * ph + (n_ - 1) * gap) / 2
        for k, lst in enumerate(lists):
            col = ORANGE if lst == "Master list" else NAVY
            lx = fig.add_axes(fr(FW - BADGE_W - 0.05 - LW - 0.08, top - (k + 1) * ph - k * gap, LW, ph)); lx.axis("off")
            lx.add_patch(FancyBboxPatch((0.02, 0.06), 0.96, 0.88, boxstyle="round,pad=0,rounding_size=0.35",
                                        fc="white", ec=col, lw=1.4, transform=lx.transAxes))
            lx.text(0.5, 0.5, f"\u2605  SYZ {lst.upper()}", ha="center", va="center", color=col, fontsize=8.5 if page == "a4" else 10.5,
                    fontweight="bold", transform=lx.transAxes)

    _draw_tags(ax, tags)
    fig.text(LEFT / FW, 0.10 / FH, SOURCE_LINE, fontsize=9, color=BLUEBERRY)
    fig.text((LEFT + plot_w) / FW, 0.10 / FH, f"Data to {close.index[-1]:%d %b %Y}".replace(" 0", " "), fontsize=9,
             color=BLUEBERRY, ha="right")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    return out


def load_trendlines(path) -> dict[str, list[Trendline]]:
    """data/trendlines.csv: ticker,start_date,start_price,end_date,end_price[,label]. Missing file → none."""
    p = Path(path)
    if not p.exists():
        return {}
    df = pd.read_csv(p)
    out: dict[str, list[Trendline]] = {}
    for r in df.itertuples(index=False):
        out.setdefault(r.ticker, []).append(Trendline((str(r.start_date), float(r.start_price)),
                                                      (str(r.end_date), float(r.end_price)),
                                                      getattr(r, "label", "Trendline") or "Trendline"))
    return out

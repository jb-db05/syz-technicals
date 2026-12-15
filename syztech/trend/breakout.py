"""Breakouts and breakdowns – a screen filter only, never part of a verdict.

Bullish breakout (Florian, 15 Dec 2026, first built on the master-list screen): the first close above a meaningful
resistance falls within the last 4 weeks, a close since then is at least 2% above the level and the latest close is
still above it. Bearish breakdown (Florian, 15 Dec 2026): the exact mirror – the first close below a meaningful support
within the last 4 weeks, a close since then at least 2% below it, the latest close still below it.

Levels (they can be much older than the 4 weeks):
  A. Base – the highest (lowest) close of the prior 52 weeks (26 at least), set 13 weeks or more before the break:
     a new 52-week closing high (low) after a quarter or more spent below (above) it.
  B. Resistance (support) – two or more swing highs (lows) of the trend rule's swings within 3% of each other and
     13 weeks or more apart, never closed beyond until the break.
When both fire, the more extreme level is reported (higher resistance, lower support). Tag BB: a close since the break
outside the Bollinger band (2σ; 20 weeks on weekly closes, 100 days on daily closes).

The same rules on both clocks: weekly closes (master-list screen) and daily closes (every other document) with every
window × 5 (4 weeks = 20 days, 13 weeks = 65 days, 52 weeks = 252 days), as for the weekly trend rule. Closes only,
nothing filled; a series with values ≤ 0 (yields, spreads that went negative) is not screened.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from .swing_levels import SWING_K, pivots, swing_threshold
from .weekly import MEDIAN_MIN, MEDIAN_WINDOW, MOVE_WINDOW, WEEKS_PER_MONTH

CONFIRM = 0.02        # a close since the break at least 2% beyond the level
ZONE_TOL = 0.03       # swing points within 3% of each other form one level
BB_K = 2.0


def _weekly_theta(w: pd.Series) -> np.ndarray:
    m = np.log(w).diff().rolling(MOVE_WINDOW, min_periods=MOVE_WINDOW).std() * np.sqrt(WEEKS_PER_MONTH)
    return (SWING_K * m.rolling(MEDIAN_WINDOW, min_periods=MEDIAN_MIN).median()).to_numpy()


def _daily_theta(s: pd.Series) -> np.ndarray:
    return swing_threshold(s).to_numpy()


@dataclass(frozen=True)
class BreakParams:
    window: int          # first close beyond the level within the last `window` closes
    base_look: int       # base: extreme close of the prior `base_look` closes …
    base_min: int        # … with at least `base_min` closes of history
    base_age: int        # … set `base_age` closes or more before the break
    zone_span: int       # swing points of one level at least `zone_span` closes apart
    bb_window: int       # Bollinger window for the BB tag
    theta: Callable[[pd.Series], np.ndarray]
    move_window: int     # history needed before swings can be read


WEEKLY = BreakParams(window=4, base_look=52, base_min=26, base_age=13, zone_span=13, bb_window=20, theta=_weekly_theta,
                     move_window=MOVE_WINDOW)
DAILY = BreakParams(window=20, base_look=252, base_min=130, base_age=65, zone_span=65, bb_window=100, theta=_daily_theta,
                    move_window=100)


@dataclass(frozen=True)
class Break:
    kind: str           # "A" base, "B" resistance / support
    level: float
    first: int          # bar of the first touch of the level (A: the extreme; B: the first swing point of the zone)
    bar: int            # bar of the first close beyond the level
    touches: int        # A: 1; B: swing points in the zone


def _valid(c: np.ndarray, level: float, b: int, up: bool) -> bool:
    if up:
        return c[b:].max() >= level * (1 + CONFIRM) and c[-1] > level
    return c[b:].min() <= level * (1 - CONFIRM) and c[-1] < level


def base_break(s: pd.Series, p: BreakParams = WEEKLY, up: bool = True) -> Break | None:
    c = s.dropna().to_numpy(dtype=float)
    n = len(c)
    for b in range(max(p.base_min, n - p.window), n):
        prior = c[max(0, b - p.base_look):b]
        j = int(np.argmax(prior)) if up else int(np.argmin(prior))
        level, hb = prior[j], b - len(prior) + j
        beyond = c[b] > level if up else c[b] < level
        if beyond and b - hb >= p.base_age and _valid(c, level, b, up):
            return Break("A", float(level), hb, b, 1)
    return None


def level_break(s: pd.Series, p: BreakParams = WEEKLY, up: bool = True) -> Break | None:
    """Break of a resistance (up) or support (down) made of two or more swing points within 3%."""
    s = s.dropna()
    if len(s) < p.move_window + 2 or (s <= 0).any():
        return None
    c, n = s.to_numpy(dtype=float), len(s)
    piv = pivots(s, p.theta(s))
    for b in range(max(1, n - p.window), n):
        pts = [(i, v) for kind, i, v, conf in piv if kind == ("H" if up else "L") and conf < b]
        best = None
        for _, lv in pts:
            first_beyond = (c[b] > lv >= c[b - 1]) if up else (c[b] < lv <= c[b - 1])
            if not first_beyond:
                continue
            past = np.flatnonzero(c[:b] > lv) if up else np.flatnonzero(c[:b] < lv)
            f = int(past[-1]) + 1 if past.size else 0          # the level held from f to the bar before the break
            zone = [(i, v) for i, v in pts if i >= f and (lv / (1 + ZONE_TOL) <= v <= lv if up else lv <= v <= lv * (1 + ZONE_TOL))]
            if len(zone) >= 2 and zone[-1][0] - zone[0][0] >= p.zone_span and _valid(c, lv, b, up):
                if best is None or (lv > best.level if up else lv < best.level):
                    best = Break("B", float(lv), zone[0][0], b, len(zone))
        if best is not None:
            return best
    return None


def _fields(s: pd.Series, p: BreakParams, up: bool) -> dict:
    a, r = base_break(s, p, up), level_break(s, p, up)
    if a is None and r is None:
        return {}
    cands = [x for x in (a, r) if x is not None]
    pick = max(cands, key=lambda x: x.level) if up else min(cands, key=lambda x: x.level)
    c = s.to_numpy(dtype=float)
    mid, sd = s.rolling(p.bb_window).mean(), s.rolling(p.bb_window).std(ddof=0)
    band = (mid + BB_K * sd if up else mid - BB_K * sd).to_numpy()
    bb = bool(np.any(c[pick.bar:] > band[pick.bar:])) if up else bool(np.any(c[pick.bar:] < band[pick.bar:]))
    pre = "bo" if up else "bd"
    return {pre: "A+B" if a and r else pick.kind, f"{pre}_lv": pick.level, f"{pre}_wk": len(c) - 1 - pick.bar,
            f"{pre}_age": pick.bar - pick.first, f"{pre}_up": float(c[-1] / pick.level - 1), f"{pre}_bb": bb,
            f"{pre}_n": pick.touches, f"{pre}_d0": f"{s.index[pick.first]:%Y-%m-%d}", f"{pre}_d": f"{s.index[pick.bar]:%Y-%m-%d}"}


def breakouts(s: pd.Series, p: BreakParams = WEEKLY) -> dict:
    """Both sides: bullish breakout fields `bo*` and bearish breakdown fields `bd*` (empty when nothing fired).
    `*_wk` = closes since the break (weeks on weekly data, days on daily data), `*_age` = closes from the first touch
    of the level to the break, `*_up` = last close vs the level (negative for a breakdown)."""
    s = s.dropna()
    if not len(s) or (s <= 0).any():
        return {}
    return {**_fields(s, p, True), **_fields(s, p, False)}


def breakout(w: pd.Series) -> dict:
    """Weekly closes, both sides (the master-list screen's entry point)."""
    return breakouts(w, WEEKLY)

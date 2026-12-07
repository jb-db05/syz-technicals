"""NYSE breadth engine for the Cross-Asset Technicals page – Syz Research replicas (never labelled Lowry).

Calculations ported verbatim from `technical_update.py` (US Equity Correction update, BUILD_SPEC v1.0, section 3.2):
Buying Power / Selling Pressure, Short-Term Index (linear scaling fitted on published readings), Volume Demand /
Supply, 90% / 80% up and down days. Inputs come from the cross-asset archive: SPX Index, NYAADV Index, NYADCL Index,
NYSE_UPVOL, NYSE_DNVOL. Holidays (advancing + declining issues <= 500) are dropped; nothing is filled.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

W_BP   = [30, 50, 70]      # BP/SP composite windows (mean 50 days = Lowry "approximately 50")
W_ST   = [6, 12, 30]       # ST composite windows (Lowry Analysis-of-Trading horizons)
VOL_BASE = 250             # rolling median window for "normal" total volume
VD_SPAN, VD_SMOOTH = 200, 10
VOL_CLIP = 150             # cap on daily total volume, % of normal (witching / rebalance days)
W_ISSUES = 0.5             # weight of the issue-share component vs the volume component
# Calibration anchors = Lowry published readings (BP, SP, ST)
LOWRY_DAILY = {'2026-09-11':(171,178,75),'2026-09-14':(171,179,75),'2026-09-15':(169,181,74),'2026-09-16':(165,185,71),
               '2026-09-17':(167,183,72),'2026-09-18':(165,187,70),'2026-10-16':(161,193,82),'2026-10-19':(160,193,81),
               '2026-10-20':(162,190,85),'2026-10-21':(162,188,86),'2026-10-22':(162,189,86),'2026-10-23':(161,190,85)}
LOWRY_MA = {6:{'2026-09-11':(177,175,80),'2026-09-17':(169,181,74),'2026-10-16':(160,194,79),'2026-10-22':(161,191,84)},
 12:{'2026-09-11':(182,173,82),'2026-09-17':(175,177,78),'2026-10-16':(158,195,77),'2026-10-22':(160,193,81)},
 30:{'2026-09-11':(188,174,86),'2026-09-17':(185,174,84),'2026-10-16':(163,189,75),'2026-10-22':(161,191,75)},
 60:{'2026-09-11':(192,178,87),'2026-09-17':(190,178,86),'2026-10-16':(177,182,81),'2026-10-22':(175,183,81)},
 90:{'2026-09-11':(192,179,86),'2026-09-17':(190,179,86),'2026-10-16':(183,182,83),'2026-10-22':(182,182,83)},
 120:{'2026-09-11':(192,180,86),'2026-09-17':(192,180,86),'2026-10-16':(185,181,84),'2026-10-22':(184,182,84)},
 200:{'2026-09-11':(192,175,87),'2026-09-17':(192,175,87),'2026-10-16':(189,177,85),'2026-10-22':(188,178,85)}}
ST_TROUGHS = [(('2022-09-15','2022-10-20'),63),(('2022-12-10','2023-01-10'),65),(('2023-03-01','2023-03-31'),68),
              (('2023-10-01','2023-11-05'),67),(('2024-04-01','2024-05-05'),68),(('2024-07-25','2024-08-20'),70),
              (('2025-03-15','2025-04-30'),66),(('2026-09-15','2026-10-05'),68),(('2020-03-01','2020-04-05'),52),
              (('2018-12-10','2019-01-05'),55)]           # Lowry chart trough readings (window, value)
ST_EXTRA = {'2026-10-08':77}

SCALE: dict = {}


def frame(archive: pd.DataFrame) -> pd.DataFrame:
    """Archive (long) -> date, px, adv, dec, upvol, dnvol on the NYSE breadth calendar."""
    from .history import series
    cols = {"px": "SPX Index", "adv": "NYAADV Index", "dec": "NYADCL Index", "upvol": "NYSE_UPVOL", "dnvol": "NYSE_DNVOL"}
    missing = [sid for sid in cols.values() if not (archive.id == sid).any()]
    if missing:
        raise ValueError(f"insufficient_data: {', '.join(missing)} not in the archive")
    df = pd.concat({k: series(archive, v) for k, v in cols.items()}, axis=1)
    df = df.dropna(subset=["adv", "dec", "upvol", "dnvol"])
    df = df[(df.adv + df.dec) > 500]
    df["px"] = df.px.ffill()          # S&P 500 close on a NYSE session where the index printed none (as the source script)
    return df.rename_axis("date").reset_index()


def composite(s, windows): return sum(s.rolling(k).mean() for k in windows) / len(windows)

def build(df):
    d = df.copy(); tot, tv = d.adv + d.dec, d.upvol + d.dnvol
    d['a_sh'], d['d_sh'] = d.adv/tot*100, d.dec/tot*100
    nv = tv.rolling(VOL_BASE, min_periods=120).median(); eff = np.minimum(tv, VOL_CLIP/100*nv)
    d['u_int'] = d.upvol/tv*eff/nv*100; d['n_int'] = d.dnvol/tv*eff/nv*100; d['u_sh'] = d.upvol/tv*100
    d['bp_raw'] = W_ISSUES*composite(d.a_sh, W_BP) + composite(d.u_int, W_BP)
    d['sp_raw'] = W_ISSUES*composite(d.d_sh, W_BP) + composite(d.n_int, W_BP)
    d['st_raw'] = W_ISSUES*composite(d.a_sh, W_ST) + composite(d.u_sh, W_ST)
    d['VD'] = (d.upvol.ewm(span=VD_SPAN).mean()/tv.ewm(span=VD_SPAN).mean()*100).ewm(span=VD_SMOOTH).mean(); d['VS'] = 100 - d.VD
    d['MA200'] = d.px.rolling(200).mean()
    # calibration (linear scaling to Lowry's scale)
    di = d.set_index('date'); xs, ys = [], []
    for col, k in [('bp_raw',0),('sp_raw',1)]:
        for dt, v in LOWRY_DAILY.items(): xs.append(di.loc[dt,col]); ys.append(v[k])
        for wdw, rows in LOWRY_MA.items():
            m = di[col].rolling(wdw).mean()
            for dt, v in rows.items(): xs.append(m.loc[dt]); ys.append(v[k])
    b, a = np.polyfit(xs, ys, 1); SCALE['bp_sp'] = (a, b); SCALE['bp_sp_mae'] = float(np.abs(a+b*np.array(xs)-np.array(ys)).mean())
    xs, ys = [], []
    for (s, e), v in ST_TROUGHS: xs.append(di.st_raw[s:e].min()); ys.append(v)
    for dt, v in LOWRY_DAILY.items(): xs.append(di.st_raw[dt]); ys.append(v[2])
    for dt, v in ST_EXTRA.items(): xs.append(di.st_raw[dt]); ys.append(v)
    for wdw, rows in LOWRY_MA.items():
        m = di.st_raw.rolling(wdw).mean()
        for dt, v in rows.items(): xs.append(m.loc[dt]); ys.append(v[2])
    b2, a2 = np.polyfit(xs, ys, 1); SCALE['st'] = (a2, b2); SCALE['st_mae'] = float(np.abs(a2+b2*np.array(xs)-np.array(ys)).mean())
    d['BP'] = (a+b*d.bp_raw).round(0); d['SP'] = (a+b*d.sp_raw).round(0); d['ST'] = (a2+b2*d.st_raw).round(0)
    return d


def thrust_days(d: pd.DataFrame) -> pd.DataFrame:
    """90% Up / Down Day: upside volume share >= 90 / <= 10 (volume leg only); 80% Up Day: >= 80."""
    u = d.upvol / (d.upvol + d.dnvol) * 100
    return pd.DataFrame({"date": d.date, "u_share": u, "up90": u >= 90, "down90": u <= 10, "up80": u >= 80})

"""Incremental history for the Cross-Asset Technicals page (Florian, 6 Dec 2026).

The full history (from 1 Jul 2004) is downloaded once, in two workbooks (part 1: equities, rates, credit;
part 2: everything else), to stay clear of the Bloomberg data limit. Each week a short workbook (start three
months back) is appended to the archive `data/crossasset/history.csv` (date, id, value).

Rules – nothing is repaired silently:
* a series must overlap the archive by at least one date, otherwise it is refused (re-run with an earlier start);
* on the overlap every value is compared with the archive; a difference is a *revision*: reported, and the archive
  value is kept unless the run is made with `accept_revisions=True`;
* a series that is new to the archive is accepted only if its export starts within 10 days of the history start;
  otherwise it is refused – its history must come from the full download first;
* dates already in the archive but missing from the overlap of the export are reported, never deleted.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ..io.bloomberg_prices import load_prices

HISTORY_START = date(2004, 7, 1)
ARCHIVE = Path("data/crossasset/history.csv")
PART1 = ("Equities", "Rates", "Credit")          # first history workbook; part 2 = the other sections
REL_TOL = 1e-9


@dataclass
class UpdateReport:
    appended: dict[str, int] = field(default_factory=dict)        # id → new dates added
    created: dict[str, int] = field(default_factory=dict)         # id → dates of a series new to the archive
    revised: dict[str, list[tuple]] = field(default_factory=dict)  # id → [(date, archive, export)]
    refused: dict[str, str] = field(default_factory=dict)         # id → reason
    missing_in_export: dict[str, int] = field(default_factory=dict)
    accepted_revisions: bool = False

    def lines(self) -> list[str]:
        out = [f"appended: {len(self.appended)} series, {sum(self.appended.values())} new values",
               f"new series: {len(self.created)}" + (f" ({', '.join(self.created)})" if self.created else "")]
        for k, rows in self.revised.items():
            d, a, e = max(rows, key=lambda r: abs(r[2] - r[1]))
            act = "export value used" if self.accepted_revisions else "archive value kept"
            out.append(f"REVISED {k}: {len(rows)} value(s) differ – largest {d:%d %b %Y} {a:g} → {e:g} ({act})")
        for k, why in self.refused.items():
            out.append(f"REFUSED {k}: {why}")
        for k, n in self.missing_in_export.items():
            out.append(f"NOTE {k}: {n} archive date(s) absent from the export overlap – kept")
        return out


def read_archive(path: str | Path = ARCHIVE) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "id": pd.Series(dtype=str),
                             "value": pd.Series(dtype=float)})
    df = pd.read_csv(path, parse_dates=["date"], dtype={"id": str, "value": float})
    return df.sort_values(["id", "date"]).reset_index(drop=True)


def series(archive: pd.DataFrame, sid: str) -> pd.Series:
    d = archive[archive.id == sid]
    return pd.Series(d.value.to_numpy(), index=pd.DatetimeIndex(d.date), name=sid)


def _same(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.isclose(a, b, rtol=REL_TOL, atol=0.0)


def update(exports, archive_path: str | Path = ARCHIVE, accept_revisions: bool = False,
           history_start: date = HISTORY_START, write: bool = True) -> tuple[pd.DataFrame, UpdateReport]:
    """Merge one or several export workbooks into the archive. Returns (new archive, report)."""
    paths = [exports] if isinstance(exports, (str, Path)) else list(exports)
    loaded = load_prices(",".join(str(p) for p in paths))
    arch = read_archive(archive_path)
    rep = UpdateReport(accepted_revisions=accept_revisions)
    keep = {sid: g for sid, g in arch.groupby("id")} if len(arch) else {}
    start_limit = pd.Timestamp(history_start) + pd.Timedelta(days=10)
    for sid in loaded.tickers:
        new = loaded.series(sid).dropna()
        if new.empty:
            rep.refused[sid] = "no values in the export"
            continue
        old = keep.get(sid)
        if old is None or old.empty:
            if new.index[0] > start_limit:
                rep.refused[sid] = (f"new to the archive but the export starts on {new.index[0]:%d %b %Y} – "
                                    "download its full history first")
                continue
            keep[sid] = pd.DataFrame({"date": new.index, "id": sid, "value": new.to_numpy()})
            rep.created[sid] = len(new)
            continue
        o = pd.Series(old.value.to_numpy(), index=pd.DatetimeIndex(old.date))
        common = o.index.intersection(new.index)
        if len(common) == 0:
            rep.refused[sid] = (f"no overlap: archive ends {o.index[-1]:%d %b %Y}, export starts {new.index[0]:%d %b %Y} – "
                                "re-run with an earlier start date")
            continue
        diff = ~_same(o[common].to_numpy(), new[common].to_numpy())
        if diff.any():
            rep.revised[sid] = [(d, float(o[d]), float(new[d])) for d in common[diff]]
            if accept_revisions:
                o.loc[common[diff]] = new[common[diff]]
        absent = o.index[(o.index >= new.index[0]) & (o.index <= new.index[-1])].difference(new.index)
        if len(absent):
            rep.missing_in_export[sid] = len(absent)
        add = new[new.index > o.index[-1]]
        merged = pd.concat([o, add])
        rep.appended[sid] = len(add)
        keep[sid] = pd.DataFrame({"date": merged.index, "id": sid, "value": merged.to_numpy()})
    out = (pd.concat(keep.values(), ignore_index=True) if keep else arch).sort_values(["id", "date"]).reset_index(drop=True)
    if write:
        p = Path(archive_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():                                    # dated backup before every write
            bk = p.parent / "backup"
            bk.mkdir(exist_ok=True)
            shutil.copy2(p, bk / f"history_{pd.Timestamp.now():%Y%m%d_%H%M%S}.csv")
        tmp = p.with_suffix(".tmp")
        out.to_csv(tmp, index=False, date_format="%Y-%m-%d")
        tmp.replace(p)
    return out, rep

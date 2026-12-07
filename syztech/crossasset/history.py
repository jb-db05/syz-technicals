"""Incremental history for the Cross-Asset Technicals page (Florian, 6 Dec 2026).

The full history (from 1 Jul 2004) is downloaded once, in two workbooks (part 1: equities, rates, credit;
part 2: everything else), to stay clear of the Bloomberg data limit. Each week a short workbook (start three
months back) is appended to the archive `data/crossasset/history.csv` (date, id, value).

Rules – nothing is repaired silently:
* a series must overlap the archive by at least one date, otherwise it is refused (re-run with an earlier start);
* on the overlap every value is compared with the archive; a difference is a *revision*: reported, and the archive
  value is kept unless the run is made with `accept_revisions=True`;
* a series that is new to the archive is accepted only from a full-history workbook (Settings start date within
  10 days of 1 Jul 2004) – whatever date its own values begin (bitcoin 2010, CDX 2011); from a short weekly
  workbook it is refused – its history must come from the full download first;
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
    notes: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [f"appended: {len(self.appended)} series, {sum(self.appended.values())} new values",
               f"new series: {len(self.created)}" + (f" ({', '.join(self.created)})" if self.created else "")]
        for k, rows in self.revised.items():
            d, a, e = max(rows, key=lambda r: abs(r[2] - r[1]))
            act = "export value used" if self.accepted_revisions else "archive value kept"
            out.append(f"REVISED {k}: {len(rows)} value(s) differ – largest {d:%d %b %Y} {a:g} → {e:g} ({act})")
        for k, why in self.refused.items():
            out.append(f"REFUSED {k}: {why}")
        out += [f"NOTE {n}" for n in self.notes]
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


LOWRY_COLUMNS = {"NYA Index - Advance Volumes": "NYSE_UPVOL", "NYA Index - Decline Volumes": "NYSE_DNVOL"}


def lowry_export(source: str | Path, out: str | Path, full_history: bool) -> Path:
    """Florian's "Lowry's" sheet (Date | SPX | NYAADV | NYADCL | NYA advance volume | NYA decline volume, pasted values)
    → an export workbook with the two volume series, ready for `update`. Columns are found by their header text;
    a sheet without them is refused. `full_history` marks the workbook as a full-history request (first load only)."""
    raw = pd.read_excel(source, sheet_name="Lowry's")
    cols = {c: sid for c, sid in LOWRY_COLUMNS.items() if c in raw.columns}
    if len(cols) < 2 or "Date" not in raw.columns:
        raise ValueError(f"insufficient_data: sheet 'Lowry's' needs columns Date, {', '.join(LOWRY_COLUMNS)}")
    raw["Date"] = pd.to_datetime(raw["Date"], errors="coerce")
    raw = raw.dropna(subset=["Date"]).sort_values("Date")
    if raw.dropna(subset=list(cols)).empty:
        raise ValueError("insufficient_data: sheet 'Lowry's' holds no volume values")
    first = HISTORY_START if full_history else raw.dropna(subset=list(cols)).Date.min()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out) as xw:
        pd.DataFrame([["Parameter", "Value"], ["Start date", pd.Timestamp(first)], ["End date", raw.Date.max()]]).to_excel(
            xw, sheet_name="Settings", header=False, index=False)
        for c, sid in cols.items():
            s = raw[["Date", c]].dropna()
            pd.DataFrame({"Date": s.Date, "Value": s[c]}).to_excel(xw, sheet_name=sid, index=False)
    return out


def has_lowry_sheet(path: str | Path) -> bool:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(path, read_only=True)
        ok = "Lowry's" in wb.sheetnames
        wb.close()
        return ok
    except Exception:
        return False


def sheet_start(path, sheet: str) -> pd.Timestamp | None:
    """Own start date of a sheet (cell J1 under the header 'Start'), used for series new to the archive."""
    if path is None or not sheet:
        return None
    from openpyxl import load_workbook
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet in wb.sheetnames else None
        v = ws["J1"].value if ws is not None and str(ws["I1"].value).strip() == "Start" else None
        wb.close()
    except Exception:
        return None
    t = pd.to_datetime(v, errors="coerce")
    return None if pd.isna(t) else pd.Timestamp(t)


def requested_start(path: str | Path) -> pd.Timestamp | None:
    """Start date on the workbook's Settings sheet (the period requested from Bloomberg), if any."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        v = wb["Settings"]["B2"].value if "Settings" in wb.sheetnames else None
        wb.close()
    except Exception:
        return None
    t = pd.to_datetime(v, errors="coerce")
    return None if pd.isna(t) else pd.Timestamp(t)


def update(exports, archive_path: str | Path = ARCHIVE, accept_revisions: bool = False,
           history_start: date = HISTORY_START, write: bool = True) -> tuple[pd.DataFrame, UpdateReport]:
    """Merge one or several export workbooks into the archive. Returns (new archive, report)."""
    paths = [exports] if isinstance(exports, (str, Path)) else list(exports)
    notes = []
    for x in list(paths):                      # a weekly workbook may carry the Lowry's sheet: add its volumes
        if Path(x).is_file() and has_lowry_sheet(x):
            try:
                paths.append(lowry_export(x, Path(archive_path).parent / "exports" / f"lowry_from_{Path(x).stem}.xlsx",
                                          full_history=False))
            except ValueError as e:
                notes.append(f"{Path(x).name}: {e}")
    loaded = load_prices(",".join(str(p) for p in paths))
    arch = read_archive(archive_path)
    rep = UpdateReport(accepted_revisions=accept_revisions, notes=notes)
    keep = {sid: g for sid, g in arch.groupby("id")} if len(arch) else {}
    start_limit = pd.Timestamp(history_start) + pd.Timedelta(days=10)
    files = {Path(x): requested_start(x) for x in paths}
    files = {f2: st for f in files for f2 in ([f] if f.is_file() else sorted(f.glob("*.xls*")))
             for st in [files[f] if f.is_file() else requested_start(f2)]}
    req = {f.name: st for f, st in files.items()}
    files_by_name = {f.name: f for f in files}
    for sid in loaded.tickers:
        new = loaded.series(sid).dropna()
        if new.empty:
            rep.refused[sid] = "no values in the export"
            continue
        old = keep.get(sid)
        if old is None or old.empty:
            fname, _, sheet = loaded.reports[sid].source.partition(" › ")
            st = sheet_start(files_by_name.get(fname), sheet) or req.get(fname)
            if st is None or st > start_limit:
                asked = "unknown" if st is None else f"{st:%d %b %Y}"
                rep.refused[sid] = (f"new to the archive but the workbook requests data from {asked} only – "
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

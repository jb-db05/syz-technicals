"""Cross-Asset Technicals – the CIO-office top layer (started 6 Dec 2026).

`universe.csv` lists every series the page reads (id, Bloomberg ticker, field, section, group);
rows flagged in `check` carry a ticker or field still to be confirmed on the terminal.
`ratios.csv` defines the cross-asset ratios and curve spreads, computed from those series.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
SECTIONS = ["Equities", "Rates", "Credit", "FX", "Commodities", "Crypto", "Volatility", "Breadth", "Sentiment"]


def load_universe(path: str | Path = HERE / "universe.csv") -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False).replace("", pd.NA)
    df["decimals"] = pd.to_numeric(df["decimals"]).astype("Int64")
    bad = sorted(set(df.asset_class) - set(SECTIONS))
    if bad:
        raise ValueError(f"unknown section(s): {bad}")
    if df.ticker.duplicated().any():
        raise ValueError(f"duplicate ids: {list(df.ticker[df.ticker.duplicated()])}")
    return df


def load_ratios(path: str | Path = HERE / "ratios.csv") -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False).replace("", pd.NA)


def legs(expr) -> list[str]:
    """'A+B+C' → ['A', 'B', 'C'] (an equal-weight basket); empty → []."""
    return [] if pd.isna(expr) else [x.strip() for x in str(expr).split("+") if x.strip()]


def build_template(out: str | Path, start, end) -> Path:
    from ..io.template import build_template as _bt
    return _bt(load_universe(), out, start, end)

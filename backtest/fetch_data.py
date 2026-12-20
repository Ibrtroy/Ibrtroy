"""Download free historical candles.

Forex and gold: Dukascopy (via dukascopy-node, bid prices).
Crypto: Binance public data archive (data.binance.vision, spot klines).

Usage:
    python fetch_data.py                       # everything in the default universe
    python fetch_data.py --only crypto
    python fetch_data.py --only forex --start 2024-01-01

Output: data/<SYMBOL>_<tf>.parquet with a UTC DatetimeIndex and columns
Open, High, Low, Close, Volume.
"""
from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)

FOREX = ["eurusd", "gbpusd", "usdjpy", "xauusd"]
CRYPTO = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
TF = "15m"

BINANCE_S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
COLS = ["Open", "High", "Low", "Close", "Volume"]


def _session() -> requests.Session:
    s = requests.Session()
    ca = os.environ.get("REQUESTS_CA_BUNDLE") or "/root/.ccr/ca-bundle.crt"
    if Path(ca).exists():
        s.verify = ca
    return s


# ---------------------------------------------------------------- crypto
def _binance_zip_to_df(raw: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        with z.open(z.namelist()[0]) as f:
            df = pd.read_csv(f, header=None, usecols=range(6))
    df.columns = ["ts", *COLS]
    # Binance switched spot timestamps to microseconds in 2025.
    ts = pd.to_numeric(df["ts"], errors="coerce")
    df = df[ts.notna()]
    ts = ts[ts.notna()].astype("int64")
    unit = "us" if ts.iloc[0] > 10**14 else "ms"
    df.index = pd.to_datetime(ts, unit=unit, utc=True)
    return df[COLS].astype(float)


def fetch_crypto(symbol: str, start: date, end: date) -> Path:
    s = _session()
    frames = []
    # full months from the monthly archive
    m = date(start.year, start.month, 1)
    first_of_this_month = date(end.year, end.month, 1)
    while m < first_of_this_month:
        name = f"{symbol}-{TF}-{m:%Y-%m}.zip"
        url = f"{BINANCE_S3}/data/spot/monthly/klines/{symbol}/{TF}/{name}"
        r = s.get(url, timeout=60)
        if r.status_code == 200:
            frames.append(_binance_zip_to_df(r.content))
        else:
            # month not published yet: fall back to daily files
            d = m
            nxt = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
            while d < nxt:
                frames += _daily(s, symbol, d)
                d += timedelta(days=1)
        m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    d = first_of_this_month
    while d <= end:
        frames += _daily(s, symbol, d)
        d += timedelta(days=1)
    df = pd.concat(frames).sort_index()
    df = df[~df.index.duplicated()]
    out = DATA / f"{symbol}_{TF}.parquet"
    df.to_parquet(out)
    print(f"[crypto] {symbol}: {len(df):,} bars {df.index[0]} -> {df.index[-1]}")
    return out


def _daily(s: requests.Session, symbol: str, d: date) -> list[pd.DataFrame]:
    name = f"{symbol}-{TF}-{d:%Y-%m-%d}.zip"
    url = f"{BINANCE_S3}/data/spot/daily/klines/{symbol}/{TF}/{name}"
    r = s.get(url, timeout=60)
    return [_binance_zip_to_df(r.content)] if r.status_code == 200 else []


# ---------------------------------------------------------------- forex
def fetch_forex(instrument: str, start: date, end: date, save: bool = True) -> Path:
    env = dict(os.environ, NODE_USE_ENV_PROXY="1",
               NODE_EXTRA_CA_CERTS=os.environ.get("NODE_EXTRA_CA_CERTS", "/root/.ccr/ca-bundle.crt"),
               NODE_NO_WARNINGS="1")
    tmp = DATA / "_raw"
    tmp.mkdir(exist_ok=True)
    cmd = ["npx", "--no-install", "dukascopy-node", "-i", instrument,
           "-from", start.isoformat(), "-to", end.isoformat(), "-t", "m15",
           "-f", "csv", "-v", "-dir", str(tmp), "-fn", f"{instrument}_m15",
           "-bs", "8", "-bp", "1200", "-r", "5", "-s"]
    subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    df = pd.read_csv(tmp / f"{instrument}_m15.csv")
    df.index = pd.to_datetime(df.pop("timestamp"), unit="ms", utc=True)
    df.columns = [c.capitalize() for c in df.columns]
    if "Volume" not in df:
        df["Volume"] = 0.0
    df = df[COLS].astype(float).sort_index()
    df = df[~df.index.duplicated()]
    out = DATA / (f"{instrument.upper()}_{TF}.parquet" if save else f"_raw/{instrument}_recent.parquet")
    df.to_parquet(out)
    print(f"[forex] {instrument.upper()}: {len(df):,} bars {df.index[0]} -> {df.index[-1]}")
    return out


def update_live(only: str | None = None) -> None:
    """Append the newest CLOSED candles so the scanner sees today's market.
    Crypto: Binance public market-data API (no key). Forex: Dukascopy."""
    s = _session()
    now = pd.Timestamp.now(tz="UTC")
    for sym in ([] if only == "forex" else CRYPTO):
        path = DATA / f"{sym}_{TF}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        start_ms = int((df.index[-1] + pd.Timedelta(TF)).timestamp() * 1000)
        rows = []
        while True:
            r = s.get("https://data-api.binance.vision/api/v3/klines",
                      params={"symbol": sym, "interval": TF, "startTime": start_ms, "limit": 1000},
                      timeout=30)
            r.raise_for_status()
            k = r.json()
            if not k:
                break
            rows += k
            if len(k) < 1000:
                break
            start_ms = k[-1][0] + 1
        new = pd.DataFrame([x[:6] for x in rows], columns=["ts", *COLS])
        if len(new):
            new.index = pd.to_datetime(new.pop("ts").astype("int64"), unit="ms", utc=True)
            new = new.astype(float)
            new = new[new.index + pd.Timedelta(TF) <= now]          # closed candles only
            df = pd.concat([df, new]).sort_index()
            df = df[~df.index.duplicated(keep="last")]
            df.to_parquet(path)
        print(f"[live] {sym}: +{len(new)} bars, last {df.index[-1]}")
    for ins in ([] if only == "crypto" else FOREX):
        path = DATA / f"{ins.upper()}_{TF}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        start = (df.index[-1] - pd.Timedelta(days=2)).date()
        recent = pd.read_parquet(fetch_forex(ins, start, now.date() + timedelta(days=1), save=False))
        recent = recent[recent.index + pd.Timedelta(TF) <= now]
        df = pd.concat([df, recent]).sort_index()
        df = df[~df.index.duplicated(keep="last")]
        df.to_parquet(path)
        print(f"[live] {ins.upper()}: last {df.index[-1]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="append newest closed candles")
    ap.add_argument("--only", choices=["crypto", "forex"])
    ap.add_argument("--start", default="2023-01-01")
    ap.add_argument("--end", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--symbols", nargs="*")
    a = ap.parse_args()
    if a.live:
        return update_live(a.only)
    start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    if a.only != "forex":
        for sym in (a.symbols or CRYPTO) if a.only == "crypto" or not a.symbols else CRYPTO:
            fetch_crypto(sym, start, end)
    if a.only != "crypto":
        for ins in (a.symbols or FOREX) if a.only == "forex" or not a.symbols else FOREX:
            fetch_forex(ins.lower(), start, end)


if __name__ == "__main__":
    sys.exit(main())

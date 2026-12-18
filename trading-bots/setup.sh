#!/usr/bin/env bash
# Install the 5 trading repos from the video and run one demo backtest per repo.
# Needs: Python 3.11+, git. For Lean also: .NET 10 SDK (https://dotnet.microsoft.com/download).
set -euo pipefail
cd "$(dirname "$0")"

python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
mkdir -p results

echo "== 01 Freqtrade =="
# With internet access the plain CLI works; run_offline.py only stubs the exchange market list.
(cd 01-freqtrade && ../.venv/bin/freqtrade backtesting -c config.json --userdir user_data \
    --strategy SampleStrategy --timerange 20251124-20251205 --export none) | tee results/01-freqtrade.txt

echo "== 02 backtesting.py =="
(cd 02-backtesting-py && ../.venv/bin/python sma_cross.py) | tee results/02-backtesting-py.txt

echo "== 03 VectorBT =="
(cd 03-vectorbt && ../.venv/bin/python sweep.py) | tee results/03-vectorbt.txt

echo "== 05 NautilusTrader =="
(cd 05-nautilus-trader && ../.venv/bin/python -W ignore ema_cross_btc.py) | tee results/05-nautilus-trader.txt

echo "== 04 Lean (C#, built from source) =="
if command -v dotnet >/dev/null; then
    [ -d .lean-src ] || git clone --depth 1 https://github.com/QuantConnect/Lean.git .lean-src
    cp 04-lean/EmaCrossDailyAlgorithm.cs .lean-src/Algorithm.CSharp/
    dotnet build .lean-src/Launcher/QuantConnect.Lean.Launcher.csproj -c Release -v q -nologo
    (cd .lean-src/Launcher/bin/Release && dotnet QuantConnect.Lean.Launcher.dll \
        --algorithm-type-name EmaCrossDailyAlgorithm --close-automatically true) \
        | grep 'STATISTICS::' | sed 's/.*STATISTICS:: //' | awk '!seen[$0]++' | tee results/04-lean.txt
else
    echo "dotnet not found: install the .NET 10 SDK to run Lean (or use 'pip install lean' + Docker)."
fi

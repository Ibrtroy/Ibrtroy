#!/usr/bin/env bash
# One-time install: Python libs + Dukascopy downloader. Then pulls 4 years of data.
set -euo pipefail
cd "$(dirname "$0")"
pip install -q -r requirements.txt
npm install --silent
python fetch_data.py            # ~1 min crypto, ~4 min per forex pair

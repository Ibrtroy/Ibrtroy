"""Download Dukascopy M1 BID+ASK candles (wrapper around data/fetch.mjs, dukascopy-node, MIT).

History: the raw datafeed.dukascopy.com .bi5 endpoint rate-limited this environment
(HTTP 429 then connection resets), so downloads go through Dukascopy's data API
(jetta.dukascopy.com) via dukascopy-node, which returns BID and ASK per minute.

Usage: python -m gauntlet.fetch   (resumable; progress in data/fetch.log)
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


def main() -> int:
    env = dict(os.environ, NODE_USE_ENV_PROXY="1")
    if os.environ.get("SSL_CERT_FILE"):
        env.setdefault("NODE_EXTRA_CA_CERTS", os.environ["SSL_CERT_FILE"])
    if not (DATA / "node_modules").exists():
        subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=DATA, check=True)
    return subprocess.call(["node", "fetch.mjs", "jobs.json"], cwd=DATA, env=env)


if __name__ == "__main__":
    sys.exit(main())

---
name: gauntlet
description: Run the gold strategy gauntlet (13 fail-closed gates across seen, unseen and synthetic markets, a doctor that diagnoses failures, an evolve loop and a sealed holdout). Use when the user wants to test, filter, evolve or audit a trading strategy for XAUUSD.
---
# /gauntlet

Folder: `mt5-gold-bot/research/gauntlet`. Python: `trading-bots/.venv/bin/python`. Run commands from the folder.

## Stages (stop and report after any stage that fails)
1. **Spec lock**: write the strategy as a spec JSON (see `gauntlet/spec.py`, `SEED_SWING_BASKET`). Hard caps:
   max_orders <= 5, fixed lot, basket stop, daily lock. No martingale. Save it under `ideas/`.
2. **Data**: `python -m gauntlet zones` shows what is cached. Missing data: `python -m gauntlet.fetch`
   (Dukascopy, throttled, resumable; log in `data/fetch.log`).
3. **Parity**: compare with H1 bars exported from the user's own MT5 (a JSON list of `openTime`, `close`, `spread`):
   `python -m gauntlet parity --broker data/broker_h1.json`. The FiveSocket demo is NOT a price or cost reference:
   its feed is generated (`runs/fivesocket/feed_check.json`, 2026-12-22). No real broker feed: say so and go on.
4. **Gates**: `python -m gauntlet run --spec ideas/<file>.json` (both accounts). Read `runs/<id>/report.md`.
5. **Evolve** (optional): `python -m gauntlet evolve --budget 300`. Then run the `strategy-doctor` agent.
6. **Audit**: run the `overfit-auditor` agent. A VETO stops here.
7. **Exam**: `python -m gauntlet exam --spec <file>` only for specs with verdict PASS. Once per spec.
8. **MT5**: port the finalist to `MQL5/Experts/GoldBasketEA.mq5`, Strategy Tester on a Windows VPS (G13), then
   demo. `portfolio-judge` for G14. Live trading is the user's decision only.

## Output contract
Verdict PASS / CONDITIONAL / REJECT, survival score with its formula and N, Z1/Z2/WFA numbers, blowup scenario,
kill switches, top failure modes. Never state a success rate.

---
name: mt5-python
description: Use the official MetaTrader5 Python package safely - install (Windows only), initialize and login, last_error, copy_rates_from, copy_rates_range and copy_ticks as pandas data, the server-time vs UTC trap, symbol_select, order_check and order_send with volume, filling and return-code handling, positions on hedging accounts, the "Algo Trading" and "Disable automatic trading through the external Python API" switches (retcode 10027), running it as a service, and when to use an EA or the official MetaTrader MCP server instead. Use when someone connects Python to MT5, pulls forex or CFD history, sends orders from Python, or gets None, IPC timeout or "AutoTrading disabled by client".
---

# MetaTrader 5 from Python

The `MetaTrader5` package talks to a running desktop terminal on the same Windows
machine. Version 5.0.6231 (27 September 2026), wheels for Python 3.6 to 3.14,
**Windows only**: there is nothing to install on macOS or Linux. It has no
indicator functions and no event callbacks, so you poll. Facts checked
15 December 2026; sources in [reference.md](reference.md). The snippets follow the
documentation; they were not run against a live terminal.

## Connect

```python
import MetaTrader5 as mt5

if not mt5.initialize(r"C:\Program Files\MetaTrader 5\terminal64.exe", timeout=60_000):
    raise SystemExit(f"initialize failed: {mt5.last_error()}")
try:
    info = mt5.account_info()
    if info is None:
        raise RuntimeError(mt5.last_error())
    if info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        raise SystemExit("connected to a non-demo account, stopping")
finally:
    mt5.shutdown()
```

- Pass the path when several terminals are installed; otherwise the package picks one.
- Without a login it uses the terminal's last account. Let the user sign in inside the
  terminal. Never ask for the password in chat or put it in the script; if a login is
  needed, read it from the environment.
- Almost every function returns `None` on failure. Check that **first**, then
  `last_error()`: -2 bad parameters, -6 not authorised, -8 auto-trading disabled,
  -10004 no connection to the terminal, -10005 timeout.

## History and the time trap

```python
from datetime import datetime, timezone
import pandas as pd

rates = mt5.copy_rates_range("EURUSD", mt5.TIMEFRAME_H1,
                             datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2026, 2, 1, tzinfo=timezone.utc))
if rates is None or len(rates) == 0:
    raise RuntimeError(mt5.last_error())
df = pd.DataFrame(rates)
df["time"] = pd.to_datetime(df["time"], unit="s")     # broker SERVER time, see below
```

- The documentation says bar times are UTC. Users' tests show they are the broker's
  **server time** (often UTC+2 or +3). Treat them as server time and measure the offset
  before joining with news, other brokers or crypto data. It changes with daylight
  saving.
- Pass timezone-aware UTC datetimes. A naive datetime is read in your PC's zone and
  shifts the range again.
- For "the latest N bars" use `copy_rates_from_pos(symbol, tf, 0, n)`. Row 0 of
  position 0 is still forming: use `start_pos=1` for closed bars.
- Call `symbol_select(symbol, True)` first, and expect broker suffixes (`EURUSD.m`).

## Orders

Only with the user's explicit go-ahead, and on demo first.

```python
def check_then_send(request: dict):
    check = mt5.order_check(request)
    if check is None or check.retcode != 0:                   # 0 = OK here, not 10009
        raise RuntimeError(f"check failed: {check and (check.retcode, check.comment)} {mt5.last_error()}")
    result = mt5.order_send(request)
    if result is None:
        raise RuntimeError(f"order_send returned None: {mt5.last_error()}")
    if result.retcode not in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_DONE_PARTIAL, mt5.TRADE_RETCODE_PLACED):
        raise RuntimeError(f"{result.retcode} {result.comment}")
    return result
```

- After an exception or a timeout, look up positions and orders by `magic` **before**
  sending again: the first order may have gone through.
- Volume must be a multiple of `symbol_info(s).volume_step`; floor it, do not round.
- `symbol_info(s).filling_mode` holds flags (1 FOK, 2 IOC); `type_filling` wants
  `mt5.ORDER_FILLING_FOK` (0) or `_IOC` (1). Map them, never pass one as the other;
  the package has no `SYMBOL_FILLING_*` constants, so define the flags yourself.
- Closing on a hedging account: send the opposite type with `position=<ticket>`.
  Without it you can open a second position.
- Retcode 10027: the **Algo Trading** button is off, or the option *Disable automatic
  trading through the external Python API* is ticked (Tools > Options > Expert
  Advisors). Ask the user to change it; MetaQuotes' pages disagree on its default.

## Python, EA or MCP?

| Use | When |
|---|---|
| Python package | research, data export, models, dashboards, slow strategies |
| EA in MQL5 | anything that must react to ticks, manage stops, or survive a PC restart on a VPS |
| Official MCP servers (build 6060+) | letting an AI assistant compile, test and inspect the terminal |

MetaTrader VPS does not run Python. If the script dies, open positions stay open:
put a stop loss on the server with every order.

The `terminal` MCP server includes tools that place and close trades. The help page
documents confirm / block switches for the built-in AI Assistant but does not say
whether they limit outside clients such as Claude Code. Assume they do not, and
connect it to a demo account.

"""Re-run the SMC setups through backtesting.py (independent engine) and
compare with smc.simulate. Usage: python crosscheck.py EURUSD"""
import sys

import pandas as pd
from backtesting import Backtest, Strategy

from run_backtest import MARKETS, load, primary
from smc import detect, simulate, stats

SYM = sys.argv[1] if len(sys.argv) > 1 else "EURUSD"


class SMCLimit(Strategy):
    setups = None
    risk_pct = 0.01

    def init(self):
        self.by_i = {int(r.i): r for r in self.setups.itertuples()}
        self.pending = None

    def next(self):
        i = len(self.data) - 1
        if self.pending is not None:
            o, r = self.pending
            hit_tp = (self.data.High[-1] >= r.tp) if r.side == 1 else (self.data.Low[-1] <= r.tp)
            if o in self.orders and (i > r.expires or hit_tp):
                o.cancel()
            if o not in self.orders:
                self.pending = None
        if self.position or self.orders or i not in self.by_i:
            return
        r = self.by_i[i]
        units = int(self.equity * self.risk_pct / r.risk)
        if units < 1:
            return
        f = self.buy if r.side == 1 else self.sell
        self.pending = (f(size=units, limit=r.entry, sl=r.sl, tp=r.tp), r)


def main():
    m = MARKETS[SYM]
    df = load(SYM)
    p = primary(m["group"])
    st = detect(df, p).setups
    mine = stats(simulate(df, st, p, cost=m.get("cost", 0.0), cost_pct=m.get("cost_pct", 0.0)))
    mine0 = stats(simulate(df, st, p))
    half_spread = m.get("cost", 0.0) / 2 / df["Close"].mean()
    bt = Backtest(df, SMCLimit, cash=1_000_000, margin=1 / 100, spread=2 * half_spread,
                  commission=m.get("cost_pct", 0.0) / 2, exclusive_orders=False,
                  trade_on_close=False, finalize_trades=True)
    res = bt.run(setups=st)
    t = res._trades
    print(f"{SYM}: setups={len(st)}")
    print(f"  smc.simulate     : trades={mine['trades']} win={mine['win_rate']*100:.1f}% "
          f"grossR={mine0['avg_r']:+.3f} netR={mine['avg_r']:+.3f}")
    print(f"  backtesting.py   : trades={len(t)} win={(t.PnL > 0).mean()*100:.1f}% "
          f"return={res['Return [%]']:.1f}% maxDD={res['Max. Drawdown [%]']:.1f}%")
    bt.plot(filename=f"reports/crosscheck_{SYM}.html", open_browser=False, resample=False)


if __name__ == "__main__":
    main()

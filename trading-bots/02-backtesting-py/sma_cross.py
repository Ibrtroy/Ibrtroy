"""backtesting.py demo: SMA crossover on GOOG daily (sample data shipped with the library).

Run:  ../.venv/bin/python sma_cross.py
Writes an interactive chart to sma_cross.html next to this file.
"""

import os
from pathlib import Path

os.environ.setdefault("TQDM_DISABLE", "1")  # quieter output

from backtesting import Backtest, Strategy
from backtesting.lib import crossover
from backtesting.test import GOOG, SMA


class SmaCross(Strategy):
    n1 = 10
    n2 = 20

    def init(self):
        self.sma1 = self.I(SMA, self.data.Close, self.n1)
        self.sma2 = self.I(SMA, self.data.Close, self.n2)

    def next(self):
        if crossover(self.sma1, self.sma2):
            self.position.close()
            self.buy()
        elif crossover(self.sma2, self.sma1):
            self.position.close()
            self.sell()


if __name__ == "__main__":
    bt = Backtest(GOOG, SmaCross, cash=10_000, commission=0.002, exclusive_orders=True, finalize_trades=True)

    print("=== Default parameters (10/20) ===")
    stats = bt.run()
    print(stats)

    print("\n=== Grid search n1 x n2 (in-sample: overfitting risk) ===")
    best = bt.optimize(
        n1=range(5, 30, 5),
        n2=range(10, 70, 5),
        maximize="Equity Final [$]",
        constraint=lambda p: p.n1 < p.n2,
    )
    print(best[["Return [%]", "Sharpe Ratio", "Max. Drawdown [%]", "# Trades"]])
    print("Best params:", best._strategy)

    out = Path(__file__).with_name("sma_cross.html")
    bt.plot(filename=str(out), open_browser=False)
    print("Chart:", out)

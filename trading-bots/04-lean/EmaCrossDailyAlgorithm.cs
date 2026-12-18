/*
 * Lean demo: daily EMA(20)/EMA(50) crossover on SPY, long-only, 2010-2020.
 * Uses the SPY daily data that ships in the Lean repo (Data/equity/usa/daily/spy.zip).
 *
 * Build/run: see ../README.md (section "04 Lean").
 */

using QuantConnect.Data;
using QuantConnect.Indicators;

namespace QuantConnect.Algorithm.CSharp
{
    public class EmaCrossDailyAlgorithm : QCAlgorithm
    {
        private Symbol _spy;
        private ExponentialMovingAverage _fast;
        private ExponentialMovingAverage _slow;

        public override void Initialize()
        {
            SetStartDate(2010, 1, 1);
            SetEndDate(2020, 12, 31);
            SetCash(100000);

            _spy = AddEquity("SPY", Resolution.Daily).Symbol;
            _fast = EMA(_spy, 20, Resolution.Daily);
            _slow = EMA(_spy, 50, Resolution.Daily);
            SetWarmUp(50, Resolution.Daily);
            SetBenchmark(_spy);
        }

        public override void OnData(Slice slice)
        {
            if (IsWarmingUp || !_slow.IsReady || !slice.ContainsKey(_spy))
            {
                return;
            }

            var invested = Portfolio[_spy].Invested;
            if (!invested && _fast > _slow)
            {
                SetHoldings(_spy, 1.0);
            }
            else if (invested && _fast < _slow)
            {
                Liquidate(_spy);
            }
        }
    }
}

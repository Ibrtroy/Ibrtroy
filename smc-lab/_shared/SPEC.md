# Rule spec v1.3

One definition per concept. The Python engine and the Pine indicator both implement this file, separately, and must
agree bar for bar. Everything is stated for the bullish side; bearish is the exact mirror. `t` is a closed bar.

## Bars and time
- Chart bars are bid OHLC, time-stamped at bar open. Timeframes tested: 5m and 15m.
- Clock for sessions and days: `America/New_York`. A trading day starts 17:00 New York.
- `ATR` = Wilder ATR(14).
- Every rule is evaluated at bar close. Nothing is moved, added or removed on past bars later.

## Order of work at the close of each bar t
1. levels, 2. pivots, 3. sweep mask, 4. finish the break found on bar t-1 (create zones), 5. update zones born before t,
6. detect a new structure break at t.

## Levels known at bar t
- `PDH/PDL`: high and low of the previous trading day (previous day that has bars).
- `H4H/H4L`: high and low of the previous completed 4-hour candle, 4h blocks counted from 17:00 New York.
- `AH/AL`: high and low of the latest completed Asia session, 20:00 to 02:00 New York.

## Pivots (swing points)
- Minor pivot high of length n=5 is confirmed at t for bar p=t-5 when `high[p] > max(high[p-5..p-1])` and
  `high[p] >= max(high[p+1..p+5])`. Low is the mirror (`<`, `<=`).
- Keep the last 5 confirmed minor highs and lows.
- Small pivot low of length 2 (same rule with n=2) is used only for inducement.

## Sweep mask (liquidity taken by a wick, close back)
`sweepLow[t]` is a bit mask. A bit is set when `low[t] < level` and `close[t] > level`:
- 1 SWING: any of the last 5 confirmed minor pivot lows (as known at t)
- 2 PD: PDL
- 4 ASIA: AL
- 8 H4: H4L (this is the CRT sweep)
- 16 EQ: the two latest confirmed minor pivot lows differ by at most 0.15 ATR, and the level is the lower of the two

## Structure break (by candle close only)
- `MH` is the latest confirmed minor pivot high, `ML` the latest low. Each can be broken once.
- Break up at t: `close[t] > MH.price`, MH not broken yet. Mark it broken. If the internal direction was down, the break
  is `MSS` (M/SHIFT); otherwise it is `BOS` (B/BOS). Direction becomes up. The first ever break counts as BOS.
- If a bar could break both, up is checked first and only one break is taken.

## Leg of a break
With p = bar of the broken pivot: origin `o` = bar of the lowest low in [p..t] (latest bar on ties). `L0 = low[o]`.

## Zones, created at the close of bar s = t+1
Skip the break when the leg is longer than 200 bars. All zones carry: direction, kind, top, bottom, break type, `L0`, bar o,
sweep = OR of `sweepLow[j]` for j in [o-2 .. min(o+2, t)], and the flags below.
- `OB`: bar b = last bar at or before o with `close < open`, at most 10 bars back. Zone = [low[b], high[b]], wicks included.
- `FVG`: largest gap `low[i] - high[i-2] > 0` for i in [o+2 .. s] (first one on ties). Zone = [high[i-2], low[i]].
  A zone needs `close[s] > bottom`, else it is not created.
- Flags: `hasFVG` = the leg left such a gap. `idm` = a small pivot low exists with its bar in (o .. t-2], confirmed by t,
  and its price is above the OB top. `second` = the previous MSS in the same direction happened at most 60 bars before t, and
  its L0 was above this L0. `eq` = the latest confirmed minor pivot low q with bar(q) < p has |q - L0| <= 0.15 ATR(t), so the
  broken high lies between two equal lows. `disc` = zone middle is below the middle of the 100-bar high/low range at s.
- Zone middle `mid = (top + bottom) / 2`.

## Zone life, checked from bar s+1
- Expires after 100 bars. Dies when a bar closes below bottom.
- When an OB or FVG dies by a close below bottom, it turns at once into a bearish `BB` (from OB) or `IFVG` (from FVG) with
  the same edges, live from the next bar. Its `L0` mirror is the highest high from s to the flip bar. BB and IFVG do not flip again.

## Entries (each zone gives at most one trade per entry model)
- `REJ` (the taught one): a bar has `low <= mid` and `close > top`. Buy at the next bar's open, market.
  If a bar closes inside the zone (`bottom <= close <= top`), the zone is weak and REJ is off for it for good.
- `MID`: buy limit at mid. `EDGE`: buy limit at top. Filled when the ask trades at the limit.
- Limits are cancelled when the zone dies or expires, at the close of that bar.

## Stops
- `ZONE`: bottom minus buffer. `SWEEP`: min(bottom, L0, lowest low from s to the signal bar) minus buffer.
- Buffer = 0.05 ATR at bar s. For shorts add the current spread, because shorts are closed at the ask.

## Targets
- Fixed 1R, 2R, 3R.
- `LIQ`: highest high from o to the signal bar. For BB: highest high from the flip bar to the signal bar. For IFVG: the parent
  leg's origin extreme `L0` (the point where the failed move began).
- `OPP`: the other side of the swept range, frozen at the bar of the sweep: PD sweep: PDH. CRT: high of candle 1. ASIA sweep: AH.
- `MM`: measured move, broken pivot price + (broken pivot price - L0).
- `LIQ`, `OPP` and `MM` are traded only when they are at least 1R away.
- R = entry price to stop price, at the real fill.

## Trade filters that are always on
- Cost gate: mean spread at entry is at most 0.20 R. One open trade per market, pattern and cell at a time.
- Time exit: 2 hours after entry at market. Anything open at the Friday 16:45 New York close is closed there.

## Golden zone pattern (own detector)
After an up break at t (MSS or BOS, type stored): `H1` = highest high from o to now, running. Retracement level x% = `H1 - x*(H1-L0)`. After price has
traded into the 0.618 level, the first bullish gap (`low[i] > high[i-2]`) whose middle lies between the 0.79 and 0.618 levels is a zone
of kind `GOLD` = [high[i-2], low[i]], stop `ZONE` = the 0.79 level minus buffer, stop `SWEEP` = L0 minus buffer, `LIQ` = H1.
The search ends when price closes below L0, makes a new high above H1 after touching 0.618, or 100 bars pass.
The zone cannot be larger than the leg. Same entries and life as other zones.

## Context features stored per zone (used only as filters)
- `htf`: internal direction of the same structure rule on 1-hour bars, last closed hour.
- `dbias`: yesterday took the high of the day before and closed back under it: -1. Took the low and closed back above: +1.
  Both or neither: 0.
- `crt`: taken from the last two completed 4-hour candles C1, C2 at the signal bar. +1 when `C2.low < C1.low` and
  `C1.low < C2.close < C1.high`, -1 for the mirror, 0 for both or neither. It counts for a zone only when the zone's bar o is not
  before the start of C2.
- `in15` (1m runs only): `L0` of the zone lies inside a 15m OB zone of the same direction that is alive at bar o.
- `hour`: New York hour of the signal bar close. London = 02 to 05, New York open = 08 to 11.

## Changes
- v1.1 (2026-12-30, before any result was opened, for fidelity to the lessons): `crt` waits for the close of 4-hour candle 2
  (lesson 393); `eq` is the equal lows formation, no sweep needed (379); targets `OPP` (401, 403, 393) and `MM` (379);
  `LIQ` for flipped zones (381, 391); golden zone also after BOS (415, 423); `in15` (421).
- v1.2: every trade also stores `mae_R`, the largest adverse move in R from entry to exit on the exit-side price.
- v1.3 (before any result was opened, owner's decision): time exit 2 hours instead of 24.

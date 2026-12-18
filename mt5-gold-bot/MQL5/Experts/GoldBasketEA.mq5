//+------------------------------------------------------------------+
//| GoldBasketEA.mq5                                                 |
//| XAUUSD M1 basket scalper: fast burst entries, optional grid adds |
//| with a FIXED lot (no martingale), close-all on basket target,    |
//| basket stop, server-side hard stop per position, daily loss halt.|
//|                                                                  |
//| Requires a HEDGING account (several positions per symbol).       |
//| Test in the Strategy Tester and on a demo account before any     |
//| real money. Past results do not predict future results.          |
//+------------------------------------------------------------------+
#property copyright "ibrtroy"
#property version   "1.00"
#property description "XAUUSD basket scalper without martingale"

#include <GoldBasket\SafeTrade.mqh>   // MIT, from claude-mt5-skills (Viprasol Tech)

//--- identity
input ulong           InpMagic          = 260518;      // Magic number
//--- signal (read on CLOSED bars only)
input ENUM_TIMEFRAMES InpTF             = PERIOD_M1;   // Signal timeframe
input int             InpFastEMA        = 20;          // Fast EMA
input int             InpSlowEMA        = 50;          // Slow EMA (trend filter)
input int             InpRSIPeriod      = 14;          // RSI period (trigger: crosses 50)
input int             InpCooldownBars   = 3;           // Bars to wait after a basket closes
//--- basket
input int             InpBurstOrders    = 3;           // Positions opened at once on a signal
input double          InpLots           = 0.01;        // Lots per position (fixed, never multiplied)
input bool            InpGridEnabled    = true;        // Add positions when price moves against the basket
input int             InpGridStepPts    = 300;         // Grid step in points (300 = 3.00 USD on gold)
input int             InpMaxGridAdds    = 3;           // Maximum grid additions per basket
//--- exits
input int             InpBasketTPPts    = 150;         // Basket target: points x total lots
input int             InpBasketSLPts    = 900;         // Basket stop: points x total lots
input int             InpHardSLPts      = 1500;        // Server-side stop on every position (points)
input double          InpDailyLossPct   = 5.0;         // Close all and halt for the day at this equity loss (%)
//--- filters
input int             InpMaxSpreadPts   = 40;          // Skip entries above this spread (points)
input int             InpStartHour      = 1;           // Trading window start (server hour)
input int             InpEndHour        = 22;          // Trading window end (server hour, exclusive)
input int             InpSlippagePts    = 30;          // Deviation for instant/request execution
input bool            InpWriteLog       = true;        // Write MQL5/Files/GoldBasket_log.csv

CTrade   g_trade;
int      g_hFast = INVALID_HANDLE;
int      g_hSlow = INVALID_HANDLE;
int      g_hRsi  = INVALID_HANDLE;
datetime g_lastBar        = 0;
datetime g_lastBasketExit = 0;
int      g_dayOfYear      = -1;
double   g_dayStartEquity = 0.0;
bool     g_haltedToday    = false;
int      g_logHandle      = INVALID_HANDLE;

struct BasketState
  {
   int      count;
   double   lots;
   double   profit;        // profit + swap, account currency
   int      side;          // +1 buy, -1 sell, 0 none / mixed
   double   lastPrice;     // open price of the newest position
   datetime lastTime;
  };

//+------------------------------------------------------------------+
double ValuePerPointPerLot()
  {
   const double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   const double tickSize  = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   if(tickValue <= 0.0 || tickSize <= 0.0)
      return 0.0;
   return tickValue * _Point / tickSize;
  }

//+------------------------------------------------------------------+
void LogEvent(const string event, const int side, const double lots, const uint retcode, const long micros)
  {
   if(g_logHandle == INVALID_HANDLE)
      return;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick))
      ZeroMemory(tick);
   FileWrite(g_logHandle, TimeToString(TimeCurrent(), TIME_DATE | TIME_SECONDS), event, side, DoubleToString(lots, 2),
             DoubleToString(tick.bid, _Digits), DoubleToString(tick.ask, _Digits),
             (long)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD), retcode, micros,
             DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2), DoubleToString(AccountInfoDouble(ACCOUNT_EQUITY), 2));
   FileFlush(g_logHandle);
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("GoldBasketEA needs a hedging account: a netting account merges the basket into one position.");
      return INIT_FAILED;
     }
   if(InpFastEMA < 1 || InpSlowEMA <= InpFastEMA || InpRSIPeriod < 2 || InpBurstOrders < 1 || InpLots <= 0.0 ||
      InpGridStepPts <= 0 || InpMaxGridAdds < 0 || InpBasketTPPts <= 0 || InpBasketSLPts <= 0 || InpHardSLPts <= 0 ||
      InpDailyLossPct <= 0.0 || InpStartHour < 0 || InpStartHour > 23 || InpEndHour < 1 || InpEndHour > 24)
     {
      Print("GoldBasketEA: invalid inputs");
      return INIT_PARAMETERS_INCORRECT;
     }
   if(SafeLots(_Symbol, InpLots) <= 0.0)
     {
      PrintFormat("GoldBasketEA: %.2f lots is below the broker minimum for %s", InpLots, _Symbol);
      return INIT_PARAMETERS_INCORRECT;
     }

   g_hFast = iMA(_Symbol, InpTF, InpFastEMA, 0, MODE_EMA, PRICE_CLOSE);
   g_hSlow = iMA(_Symbol, InpTF, InpSlowEMA, 0, MODE_EMA, PRICE_CLOSE);
   g_hRsi  = iRSI(_Symbol, InpTF, InpRSIPeriod, PRICE_CLOSE);
   if(g_hFast == INVALID_HANDLE || g_hSlow == INVALID_HANDLE || g_hRsi == INVALID_HANDLE)
     {
      Print("GoldBasketEA: indicator handle failed, error ", GetLastError());
      return INIT_FAILED;
     }

   g_trade.SetExpertMagicNumber(InpMagic);
   g_trade.SetDeviationInPoints(InpSlippagePts);
   if(!SetFilling(g_trade, _Symbol))
     {
      Print("GoldBasketEA: no supported filling mode for ", _Symbol);
      return INIT_FAILED;
     }

   if(InpWriteLog)
     {
      g_logHandle = FileOpen("GoldBasket_log.csv", FILE_WRITE | FILE_READ | FILE_CSV | FILE_SHARE_READ | FILE_ANSI, ',');
      if(g_logHandle != INVALID_HANDLE)
        {
         if(FileSize(g_logHandle) == 0)
            FileWrite(g_logHandle, "time", "event", "side", "lots", "bid", "ask", "spread", "retcode", "micros", "balance", "equity");
         FileSeek(g_logHandle, 0, SEEK_END);
        }
     }
   return INIT_SUCCEEDED;
  }

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   if(g_hFast != INVALID_HANDLE) IndicatorRelease(g_hFast);
   if(g_hSlow != INVALID_HANDLE) IndicatorRelease(g_hSlow);
   if(g_hRsi  != INVALID_HANDLE) IndicatorRelease(g_hRsi);
   if(g_logHandle != INVALID_HANDLE)
      FileClose(g_logHandle);
  }

//+------------------------------------------------------------------+
BasketState ReadBasket()
  {
   BasketState b;
   b.count = 0; b.lots = 0.0; b.profit = 0.0; b.side = 0; b.lastPrice = 0.0; b.lastTime = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      const ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || PositionGetString(POSITION_SYMBOL) != _Symbol || (ulong)PositionGetInteger(POSITION_MAGIC) != InpMagic)
         continue;
      const int side = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
      b.side = (b.count == 0 || b.side == side) ? side : 0;
      b.count++;
      b.lots   += PositionGetDouble(POSITION_VOLUME);
      b.profit += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
      const datetime t = (datetime)PositionGetInteger(POSITION_TIME);
      if(t >= b.lastTime)
        {
         b.lastTime  = t;
         b.lastPrice = PositionGetDouble(POSITION_PRICE_OPEN);
        }
     }
   return b;
  }

//+------------------------------------------------------------------+
//| Close every position of this EA. Downward loop: closing shifts   |
//| the list. Up to 3 passes for requotes; never an endless loop.    |
//+------------------------------------------------------------------+
bool CloseAll(const string why)
  {
   for(int pass = 0; pass < 3; pass++)
     {
      int left = 0;
      for(int i = PositionsTotal() - 1; i >= 0; i--)
        {
         const ulong ticket = PositionGetTicket(i);
         if(ticket == 0 || PositionGetString(POSITION_SYMBOL) != _Symbol || (ulong)PositionGetInteger(POSITION_MAGIC) != InpMagic)
            continue;
         const double lots = PositionGetDouble(POSITION_VOLUME);
         const ulong  t0   = GetMicrosecondCount();
         const bool   sent = g_trade.PositionClose(ticket);
         const uint   code = g_trade.ResultRetcode();
         LogEvent("close:" + why, 0, lots, code, (long)(GetMicrosecondCount() - t0));
         if(!sent || (code != TRADE_RETCODE_DONE && code != TRADE_RETCODE_DONE_PARTIAL && code != TRADE_RETCODE_POSITION_CLOSED))
           {
            PrintFormat("CloseAll(%s): ticket %I64u retcode %u %s", why, ticket, code, g_trade.ResultRetcodeDescription());
            left++;
           }
        }
      if(left == 0)
        {
         g_lastBasketExit = iTime(_Symbol, InpTF, 0);
         return true;
        }
     }
   return false;
  }

//+------------------------------------------------------------------+
bool OpenOne(const ENUM_ORDER_TYPE type, const string why)
  {
   const ulong t0 = GetMicrosecondCount();
   const bool  ok = SafeMarketOrder(g_trade, _Symbol, type, InpLots, InpHardSLPts * _Point, 0.0);
   LogEvent("open:" + why, type == ORDER_TYPE_BUY ? 1 : -1, InpLots, g_trade.ResultRetcode(), (long)(GetMicrosecondCount() - t0));
   return ok;
  }

//+------------------------------------------------------------------+
bool SpreadOk()
  {
   return SymbolInfoInteger(_Symbol, SYMBOL_SPREAD) <= InpMaxSpreadPts;
  }

//+------------------------------------------------------------------+
bool InSession()
  {
   MqlDateTime now;
   TimeToStruct(TimeCurrent(), now);
   if(InpStartHour < InpEndHour)
      return now.hour >= InpStartHour && now.hour < InpEndHour;
   return now.hour >= InpStartHour || now.hour < InpEndHour;   // window across midnight
  }

//+------------------------------------------------------------------+
//| +1 buy, -1 sell, 0 nothing. Uses bars 1 and 2 (closed bars).     |
//+------------------------------------------------------------------+
int ReadSignal()
  {
   double fast[], slow[], rsi[], close[];
   ArraySetAsSeries(fast, true);
   ArraySetAsSeries(slow, true);
   ArraySetAsSeries(rsi, true);
   ArraySetAsSeries(close, true);
   if(CopyBuffer(g_hFast, 0, 1, 2, fast) != 2 || CopyBuffer(g_hSlow, 0, 1, 2, slow) != 2 ||
      CopyBuffer(g_hRsi, 0, 1, 2, rsi) != 2 || CopyClose(_Symbol, InpTF, 1, 2, close) != 2)
      return 0;                                    // data not ready: no trade
   // index 0 = bar 1 (last closed), index 1 = bar 2
   if(fast[0] > slow[0] && close[0] > fast[0] && rsi[1] < 50.0 && rsi[0] >= 50.0)
      return 1;
   if(fast[0] < slow[0] && close[0] < fast[0] && rsi[1] > 50.0 && rsi[0] <= 50.0)
      return -1;
   return 0;
  }

//+------------------------------------------------------------------+
void OnTick()
  {
   //--- new trading day: reset the daily loss reference
   MqlDateTime now;
   TimeToStruct(TimeCurrent(), now);
   if(now.day_of_year != g_dayOfYear)
     {
      g_dayOfYear      = now.day_of_year;
      g_dayStartEquity = AccountInfoDouble(ACCOUNT_EQUITY);
      g_haltedToday    = false;
     }

   const BasketState b = ReadBasket();
   const double vpp = ValuePerPointPerLot();
   if(vpp <= 0.0)
      return;

   //--- daily loss halt: checked on every tick, basket or not
   if(!g_haltedToday && AccountInfoDouble(ACCOUNT_EQUITY) <= g_dayStartEquity * (1.0 - InpDailyLossPct / 100.0))
     {
      CloseAll("daily-loss");
      g_haltedToday = true;
      PrintFormat("GoldBasketEA: daily loss limit %.1f%% reached, trading halted until tomorrow", InpDailyLossPct);
      return;
     }

   //--- manage an open basket
   if(b.count > 0)
     {
      if(b.profit >= InpBasketTPPts * vpp * b.lots)
        {
         CloseAll("basket-tp");
         return;
        }
      if(b.profit <= -InpBasketSLPts * vpp * b.lots)
        {
         CloseAll("basket-sl");
         return;
        }
      if(InpGridEnabled && b.side != 0 && b.count < InpBurstOrders + InpMaxGridAdds && SpreadOk())
        {
         MqlTick tick;
         if(SymbolInfoTick(_Symbol, tick))
           {
            const double against = (b.side > 0) ? (b.lastPrice - tick.ask) : (tick.bid - b.lastPrice);
            if(against >= InpGridStepPts * _Point)
               OpenOne(b.side > 0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, "grid");
           }
        }
      return;
     }

   //--- no basket: look for an entry once per new bar
   const datetime bar = iTime(_Symbol, InpTF, 0);
   if(bar == 0 || bar == g_lastBar)
      return;
   g_lastBar = bar;

   if(g_haltedToday || !InSession() || !SpreadOk())
      return;
   if(g_lastBasketExit > 0 && Bars(_Symbol, InpTF, g_lastBasketExit, bar) <= InpCooldownBars)
      return;

   const int signal = ReadSignal();
   if(signal == 0)
      return;
   const ENUM_ORDER_TYPE type = (signal > 0) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   for(int i = 0; i < InpBurstOrders; i++)
     {
      if(!OpenOne(type, "burst"))
         break;                                    // stop the burst on the first refusal
     }
  }
//+------------------------------------------------------------------+

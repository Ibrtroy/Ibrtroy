//+------------------------------------------------------------------+
//| SafeTrade.mqh - checked order sending for MetaTrader 5 EAs        |
//| Part of claude-mt5-skills (MIT). Compiled on MetaEditor build 6380|
//+------------------------------------------------------------------+
#property copyright "Viprasol Tech Private Limited"
#include <Trade\Trade.mqh>

//--- Round DOWN to the broker's step; 0 means "do not trade", never "use the minimum".
double SafeLots(const string symbol, const double wanted)
  {
   const double lo   = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
   const double hi   = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX);
   const double step = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
   if(step <= 0.0 || !MathIsValidNumber(wanted) || wanted < lo)
      return 0.0;
   // the small addend keeps 0.3/0.1 = 2.9999999999999996 from losing a step
   const double lots = MathFloor(MathMin(wanted, hi) / step + 1e-7) * step;
   return lots < lo ? 0.0 : NormalizeDouble(lots, 8);
  }

//--- Prices must sit on the tick grid, which is not always _Point (metals, indices, futures).
double SafePrice(const string symbol, const double price)
  {
   const double tick   = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   const int    digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   return tick > 0.0 ? NormalizeDouble(MathRound(price / tick) * tick, digits) : NormalizeDouble(price, digits);
  }

//--- Is algo trading allowed at all four levels? `why` names the one that blocks.
bool TradingAllowed(const string symbol, string &why)
  {
   why = "";
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED))
      why = "Algo Trading is off in the terminal";
   else if(!MQLInfoInteger(MQL_TRADE_ALLOWED))
      why = "Algo Trading is off in this program's settings";
   else if(!AccountInfoInteger(ACCOUNT_TRADE_EXPERT))
      why = "the trade server forbids Expert Advisors on this account";
   else if(!AccountInfoInteger(ACCOUNT_TRADE_ALLOWED))
      why = "trading is disabled for this account (investor login?)";
   else if(SymbolInfoInteger(symbol, SYMBOL_TRADE_MODE) != SYMBOL_TRADE_MODE_FULL)
      why = "the symbol is close-only, long-only, short-only or disabled";
   return why == "";
  }

//--- FOK or IOC if the symbol allows it. CTrade's helper never picks Return, which is valid everywhere except
//--- Market execution, so exchange symbols without FOK/IOC flags need this step.
bool SetFilling(CTrade &sender, const string symbol)
  {
   if(sender.SetTypeFillingBySymbol(symbol))
      return true;
   if(SymbolInfoInteger(symbol, SYMBOL_TRADE_EXEMODE) == SYMBOL_TRADE_EXECUTION_MARKET)
      return false;
   sender.SetTypeFilling(ORDER_FILLING_RETURN);
   return true;
  }

//--- Codes where one more try with a fresh price makes sense. Everything else is final.
bool IsRetryable(const uint retcode)
  {
   return retcode == TRADE_RETCODE_REQUOTE || retcode == TRADE_RETCODE_PRICE_CHANGED;
  }

//--- Market order with stop loss and take profit given as distances in price units.
//--- The stop loss is required: 0, a negative number or NaN (an ATR that is not ready) sends NOTHING, unless
//--- allow_no_stop is true and the distance is exactly 0. A take profit of 0 means none.
//--- true  = the server accepted it: filled, partly filled (logged) or still working. Do not send it again.
//--- false = nothing was opened, or after a timeout the state is unknown: look at positions before trying again.
bool SafeMarketOrder(CTrade &sender, const string symbol, const ENUM_ORDER_TYPE type, const double wanted_lots,
                     const double sl_distance, const double tp_distance, const int max_tries = 2, const bool allow_no_stop = false)
  {
   string why;
   if(type != ORDER_TYPE_BUY && type != ORDER_TYPE_SELL)
      return false;
   if(!MathIsValidNumber(sl_distance) || !MathIsValidNumber(tp_distance) || sl_distance < 0.0 || tp_distance < 0.0 ||
      (sl_distance == 0.0 && !allow_no_stop))
     {
      PrintFormat("SafeMarketOrder: bad stop distance (sl %g, tp %g), nothing sent", sl_distance, tp_distance);
      return false;
     }
   if(!TradingAllowed(symbol, why))
     {
      Print("SafeMarketOrder: ", why);
      return false;
     }
   const double lots = SafeLots(symbol, wanted_lots);
   if(lots <= 0.0)
     {
      PrintFormat("SafeMarketOrder: %.4f lots is below the minimum for %s, trade skipped", wanted_lots, symbol);
      return false;
     }
   const double min_gap = SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL) * SymbolInfoDouble(symbol, SYMBOL_POINT);
   const int    side    = (type == ORDER_TYPE_BUY) ? 1 : -1;
   if(!SetFilling(sender, symbol))
     {
      Print("SafeMarketOrder: no supported filling mode for ", symbol);
      return false;
     }

   sender.SetAsyncMode(false);                                     // an async result would only mean "sent"

   for(int attempt = 1; attempt <= max_tries; attempt++)
     {
      MqlTick tick;
      if(!SymbolInfoTick(symbol, tick) || tick.ask <= 0.0 || tick.bid <= 0.0)
         return false;
      const double open  = (side > 0) ? tick.ask : tick.bid;
      const double close = (side > 0) ? tick.bid : tick.ask;      // stops trigger on the closing side
      const double sl    = (sl_distance > 0.0) ? SafePrice(symbol, open - side * sl_distance) : 0.0;
      const double tp    = (tp_distance > 0.0) ? SafePrice(symbol, open + side * tp_distance) : 0.0;
      if((sl > 0.0 && side * (close - sl) < min_gap) || (tp > 0.0 && side * (tp - close) < min_gap) ||
         (sl_distance > 0.0 && sl <= 0.0) || (tp_distance > 0.0 && tp <= 0.0))
        {
         Print("SafeMarketOrder: stop loss or take profit is inside the broker's stops level");
         return false;
        }
      double margin = 0.0;
      if(!OrderCalcMargin(type, symbol, lots, open, margin) || margin > AccountInfoDouble(ACCOUNT_MARGIN_FREE))
        {
         Print("SafeMarketOrder: not enough free margin");
         return false;
        }
      const bool sent = sender.PositionOpen(symbol, type, lots, open, sl, tp);
      const uint code = sender.ResultRetcode();
      if(sent && (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_DONE_PARTIAL || code == TRADE_RETCODE_PLACED))
        {
         if(code != TRADE_RETCODE_DONE)
            PrintFormat("SafeMarketOrder: retcode %u, filled %.4f of %.4f lots", code, sender.ResultVolume(), lots);
         return true;
        }
      PrintFormat("SafeMarketOrder: attempt %d, retcode %u %s", attempt, code, sender.ResultRetcodeDescription());
      if(!IsRetryable(code))                                       // timeouts are NOT retried: the order may be live
         return false;
     }
   return false;
  }
//+------------------------------------------------------------------+

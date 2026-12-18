//+------------------------------------------------------------------+
//| ClosedBarEma.mq5 - indicator skeleton: buffers, prev_calculated,  |
//| another indicator's handle, and arrows that never repaint.        |
//| Part of claude-mt5-skills (MIT). Compiled on MetaEditor build 6380|
//+------------------------------------------------------------------+
#property copyright "Viprasol Tech Private Limited"
#property indicator_chart_window
#property indicator_buffers 3
#property indicator_plots   2
#property indicator_label1  "EMA"
#property indicator_type1   DRAW_LINE
#property indicator_color1  clrGoldenrod
#property indicator_width1  2
#property indicator_label2  "Cross up"
#property indicator_type2   DRAW_ARROW
#property indicator_color2  clrSeaGreen

input int InpPeriod = 50;   // EMA period
input int InpRsi    = 14;   // RSI filter period

double g_ema[];             // plot 0
double g_arrow[];           // plot 1
double g_rsi[];             // calculation only, not drawn
int    g_rsi_handle = INVALID_HANDLE;

int OnInit()
  {
   if(InpPeriod < 2 || InpRsi < 2)
      return INIT_PARAMETERS_INCORRECT;
   SetIndexBuffer(0, g_ema, INDICATOR_DATA);
   SetIndexBuffer(1, g_arrow, INDICATOR_DATA);
   SetIndexBuffer(2, g_rsi, INDICATOR_CALCULATIONS);
   PlotIndexSetInteger(1, PLOT_ARROW, 233);
   PlotIndexSetDouble(1, PLOT_EMPTY_VALUE, EMPTY_VALUE);
   PlotIndexSetInteger(0, PLOT_DRAW_BEGIN, InpPeriod - 1);
   g_rsi_handle = iRSI(_Symbol, _Period, InpRsi, PRICE_CLOSE);
   return g_rsi_handle == INVALID_HANDLE ? INIT_FAILED : INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   if(g_rsi_handle != INVALID_HANDLE)
      IndicatorRelease(g_rsi_handle);
  }

int OnCalculate(const int rates_total, const int prev_calculated, const datetime &time[], const double &open[],
                const double &high[], const double &low[], const double &close[], const long &tick_volume[],
                const long &volume[], const int &spread[])
  {
   if(rates_total <= InpPeriod + InpRsi || BarsCalculated(g_rsi_handle) < rates_total)
      return 0;                                  // not ready: 0 asks for a full recalculation on the next call
   // Here index 0 is the OLDEST bar and rates_total-1 the forming one. State the direction, do not assume it.
   ArraySetAsSeries(time, false);
   ArraySetAsSeries(low, false);
   ArraySetAsSeries(close, false);
   const int todo = (prev_calculated > 0) ? rates_total - prev_calculated + 1 : rates_total;
   if(CopyBuffer(g_rsi_handle, 0, 0, todo, g_rsi) != todo)
      return 0;

   const int    warmup = MathMax(InpPeriod, InpRsi);   // both averages need their first values
   const double k = 2.0 / (InpPeriod + 1.0);
   int start = prev_calculated - 1;              // redo the bar that was still forming last time
   if(prev_calculated <= 0)
     {
      g_ema[0]   = close[0];
      g_arrow[0] = EMPTY_VALUE;
      start = 1;
     }
   for(int i = start; i < rates_total && !IsStopped(); i++)
     {
      g_ema[i]   = close[i] * k + g_ema[i - 1] * (1.0 - k);
      g_arrow[i] = EMPTY_VALUE;
      // Signals only on closed bars: the last index is still forming, so an arrow there could vanish.
      if(i > warmup && i < rates_total - 1 && close[i] > g_ema[i] && close[i - 1] <= g_ema[i - 1] && g_rsi[i] > 50.0)
         g_arrow[i] = low[i];
     }
   return rates_total;
  }
//+------------------------------------------------------------------+

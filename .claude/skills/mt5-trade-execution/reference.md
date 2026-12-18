# Sources (checked 15 December 2026)

- MqlTradeRequest, MqlTradeResult, MqlTradeCheckResult: https://www.mql5.com/en/docs/constants/structures/mqltraderequest , https://www.mql5.com/en/docs/constants/structures/mqltraderesult , https://www.mql5.com/en/docs/constants/structures/mqltradecheckresult
- OrderSend, OrderSendAsync, OrderCheck: https://www.mql5.com/en/docs/trading/ordersend , https://www.mql5.com/en/docs/trading/ordersendasync , https://www.mql5.com/en/docs/trading/ordercheck
- OrderCheck success is retcode 0: https://www.mql5.com/en/book/automation/experts/experts_mqltradecheckresult
- Return codes: https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes
- Filling flags and execution modes: https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants ; order values: https://www.mql5.com/en/book/automation/experts/experts_execution_filling ; pending orders and BOC: https://www.mql5.com/en/docs/constants/tradingconstants/orderproperties
- CTrade: https://www.mql5.com/en/docs/standardlibrary/tradeclasses/ctrade
- Deviation and SL/TP at opening: https://www.mql5.com/en/book/automation/experts/experts_market_buy_sell
- Stops and freeze level: https://www.mql5.com/en/book/automation/symbols/symbols_spreads_levels
- Position ticket and identifier: https://www.mql5.com/en/docs/constants/tradingconstants/positionproperties ; PositionSelect on hedging accounts: https://www.mql5.com/en/docs/trading/positionselect
- OnTradeTransaction: https://www.mql5.com/en/docs/event_handlers/ontradetransaction

Checked directly on MetaEditor build 6380: ORDER_FILLING_BOC is 3, and the
template and snippets compile with 0 errors and 0 warnings.

Read in the Trade.mqh shipped with that build: SetTypeFillingBySymbol tests only the FOK
and IOC flags, and PositionClose(symbol) on hedging accounts also matches the magic number
(the documentation page only says "lowest ticket").

Not from MetaQuotes: the grouping of return codes into retry / check / stop. Two
official pages disagree on the default of an unset `type_filling` (Return vs FOK).

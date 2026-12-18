# Sources (checked 15 December 2026)

- MT4 licences no longer sold: https://www.metatrader4.com/en/brokers ; MT4 builds: https://www.metatrader4.com/en/releasenotes
- Migration overview: https://www.mql5.com/en/docs/migration
- "Migrating from MQL4 to MQL5" (function table): https://www.mql5.com/en/articles/81
- MQL4 build 600 changes: https://docs.mql4.com/mql4changes
- MQL4 OrderSend and OrderSelect: https://docs.mql4.com/trading/ordersend , https://docs.mql4.com/trading/orderselect
- Orders, deals and positions: https://www.mql5.com/en/book/automation/experts/experts_order_deal_position
- History access: https://www.mql5.com/en/book/automation/experts/experts_history_select
- ObjectCreate: https://www.mql5.com/en/docs/objects/objectcreate

Tested on MetaEditor build 6380: all 105 MQL4 names in the linter are rejected as
undeclared identifiers, and a leftover `int start()` compiles without a warning, and so does
`if(OrdersTotal() == 0)` before a buy.

OrdersTotal (pending orders): https://www.mql5.com/en/docs/trading/orderstotal

# Sources (checked 15 December 2026)

- Package: https://pypi.org/project/MetaTrader5/ ; documentation: https://www.mql5.com/en/docs/python_metatrader5
- initialize: https://www.mql5.com/en/docs/python_metatrader5/mt5initialize_py , https://www.mql5.com/en/book/advanced/python/python_init
- copy_rates_from (UTC statement): https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrom_py
- User tests that returned times are server time: https://www.mql5.com/en/forum/517653 , https://www.mql5.com/en/forum/518264
- order_check and order_send: https://www.mql5.com/en/book/advanced/python/python_ordercheck_ordersend , https://www.mql5.com/en/docs/python_metatrader5/mt5ordersend_py
- last_error: https://www.mql5.com/en/docs/python_metatrader5/mt5lasterror_py
- Python trading switch: https://www.metatrader5.com/en/terminal/help/startworking/settings , https://www.mql5.com/en/book/advanced/python/python_install
- MCP configuration and the assistant's limits: https://www.metatrader5.com/en/terminal/help/mcp_and_ai/configuration

Checked in the installed package 5.0.6231 (Python 3.14, numpy 2.5.5): the constants
used in the skill exist, error -10004 is RES_E_INTERNAL_FAIL_CONNECT, and there are
no SYMBOL_FILLING_* constants.

Not settled by a MetaQuotes source: the time zone of returned bars (documentation and
user tests disagree), the default of the Python trading switch (two official pages
disagree), and order_send returning None (common experience).

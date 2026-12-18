# Sources (checked 15 December 2026)

- Trade permissions: https://www.mql5.com/en/docs/runtime/tradepermission
- OnInit: https://www.mql5.com/en/docs/event_handlers/oninit ; OnDeinit reasons: https://www.mql5.com/en/docs/constants/namedconstants/uninit ; 2.5 second limit: https://www.mql5.com/en/docs/runtime/event_fire
- Variables survive a chart change: https://www.mql5.com/en/book/applications/runtime/runtime_lifecycle
- Global variables: https://www.mql5.com/en/docs/globals
- VPS migration: https://www.metatrader5.com/en/terminal/help/virtual_hosting/virtual_hosting_migration ; VPS rules: https://www.mql5.com/en/vps/rules
- WebRequest: https://www.mql5.com/en/docs/network/webrequest ; error codes: https://www.mql5.com/en/docs/constants/errorswarnings/errorcodes
- Release notes: https://www.metatrader5.com/en/releasenotes
- Market rules: https://www.mql5.com/en/market/rules ; checks before publication (2016): https://www.mql5.com/en/articles/2555
- CPU targets: https://www.metatrader5.com/en/metaeditor/help/development/compile

That files and global variables are not migrated to the VPS is inferred from their
absence in the published list. The order for rebuilding state is engineering advice.

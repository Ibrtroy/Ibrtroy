# Sources (checked 15 December 2026)

- MetaEditor command line (/compile, /include, /log, /s): https://www.metatrader5.com/en/metaeditor/help/beginning/integration_ide
- /utf8 in build 6380, AVX2 default in build 5800: https://www.metatrader5.com/en/releasenotes
- CPU targets and the Market: https://www.metatrader5.com/en/metaeditor/help/development/compile
- MetaEditor MCP server: https://www.metatrader5.com/en/metaeditor/help/mcp_and_ai/capabilities
- Indicator functions return handles: https://www.mql5.com/en/docs/indicators/ima ; CopyBuffer results: https://www.mql5.com/en/docs/series/copybuffer
- SetIndexBuffer resets the array direction: https://www.mql5.com/en/docs/customind/setindexbuffer
- Checks before publication: https://www.mql5.com/en/articles/2555
- WebRequest: https://www.mql5.com/en/docs/network/webrequest

Tested on MetaEditor build 6380: exit code 1 after a successful compile and 0 after
a failed one, both log encodings, /s, and that the example in the skill compiles
with 0 errors and 0 warnings. MetaQuotes does not document the exit code, so it may
change; the log is the reliable source.

The linter was run on over 600 public files, including MetaQuotes' standard
library and examples, to remove false alarms. MetaQuotes' own sample EAs trigger
some warnings too: they are teaching code, without full checks.

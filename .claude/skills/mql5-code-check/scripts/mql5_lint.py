#!/usr/bin/env python3
"""Check MQL5 source for bugs the compiler does not report, list MQL4 leftovers with their MQL5
replacements, and read MetaEditor compile logs.

  mql5_lint.py check MyEA.mq5 [more files or folders] [--strict]
  mql5_lint.py log MyEA.log
  mql5_lint.py --self-test

Static text analysis: it never runs or compiles code and makes no network calls. It is a reviewer's
checklist, not proof that an EA is safe. Exit codes: 0 = no errors, 1 = errors found (with --strict also
warnings), 2 = could not read the input.
"""
from __future__ import annotations

import argparse
import re
import sys
from functools import cache
from pathlib import Path
from typing import NamedTuple

SUFFIXES = {".mq5", ".mqh"}
LEVELS = ("error", "warning", "info")


class Finding(NamedTuple):
    file: str
    line: int
    level: str
    rule: str
    text: str


# ---------------------------------------------------------------- MQL4 -> MQL5
MQL4_VARS = {
    "Ask": "SymbolInfoDouble(_Symbol, SYMBOL_ASK) or SymbolInfoTick",
    "Bid": "SymbolInfoDouble(_Symbol, SYMBOL_BID) or SymbolInfoTick",
    "Point": "_Point",
    "Digits": "_Digits",
    "Bars": "Bars(_Symbol, _Period)",
    "OP_BUY": "POSITION_TYPE_BUY (open trade) or ORDER_TYPE_BUY (request)",
    "OP_SELL": "POSITION_TYPE_SELL (open trade) or ORDER_TYPE_SELL (request)",
    "OP_BUYLIMIT": "ORDER_TYPE_BUY_LIMIT",
    "OP_SELLLIMIT": "ORDER_TYPE_SELL_LIMIT",
    "OP_BUYSTOP": "ORDER_TYPE_BUY_STOP",
    "OP_SELLSTOP": "ORDER_TYPE_SELL_STOP",
    "SELECT_BY_POS": "PositionGetTicket(i) / OrderGetTicket(i)",
    "SELECT_BY_TICKET": "PositionSelectByTicket / OrderSelect(ticket)",
    "MODE_TRADES": "PositionsTotal and OrdersTotal loops",
    "MODE_HISTORY": "HistorySelect, then HistoryDealsTotal",
}
MQL4_CALLS = {
    "AccountBalance": "AccountInfoDouble(ACCOUNT_BALANCE)",
    "AccountEquity": "AccountInfoDouble(ACCOUNT_EQUITY)",
    "AccountFreeMargin": "AccountInfoDouble(ACCOUNT_MARGIN_FREE)",
    "AccountFreeMarginCheck": "OrderCalcMargin or OrderCheck",
    "AccountMargin": "AccountInfoDouble(ACCOUNT_MARGIN)",
    "AccountProfit": "AccountInfoDouble(ACCOUNT_PROFIT)",
    "AccountNumber": "AccountInfoInteger(ACCOUNT_LOGIN)",
    "AccountLeverage": "AccountInfoInteger(ACCOUNT_LEVERAGE)",
    "AccountCurrency": "AccountInfoString(ACCOUNT_CURRENCY)",
    "AccountCompany": "AccountInfoString(ACCOUNT_COMPANY)",
    "MarketInfo": "SymbolInfoDouble / SymbolInfoInteger",
    "RefreshRates": "SymbolInfoTick (prices are never cached in MQL5)",
    "OrderClose": "CTrade::PositionClose (a position), by ticket",
    "OrderCloseBy": "CTrade::PositionCloseBy",
    "OrderDelete": "CTrade::OrderDelete (pending orders)",
    "OrderModify": "CTrade::PositionModify (SL/TP) or CTrade::OrderModify (pending)",
    "OrderTicket": "PositionGetInteger(POSITION_TICKET) / OrderGetInteger(ORDER_TICKET)",
    "OrderLots": "PositionGetDouble(POSITION_VOLUME)",
    "OrderType": "PositionGetInteger(POSITION_TYPE) / OrderGetInteger(ORDER_TYPE)",
    "OrderSymbol": "PositionGetString(POSITION_SYMBOL)",
    "OrderMagicNumber": "PositionGetInteger(POSITION_MAGIC)",
    "OrderOpenPrice": "PositionGetDouble(POSITION_PRICE_OPEN)",
    "OrderOpenTime": "PositionGetInteger(POSITION_TIME)",
    "OrderClosePrice": "HistoryDealGetDouble(deal, DEAL_PRICE) on the exit deal",
    "OrderCloseTime": "HistoryDealGetInteger(deal, DEAL_TIME) on the exit deal",
    "OrderStopLoss": "PositionGetDouble(POSITION_SL)",
    "OrderTakeProfit": "PositionGetDouble(POSITION_TP)",
    "OrderProfit": "PositionGetDouble(POSITION_PROFIT)",
    "OrderSwap": "PositionGetDouble(POSITION_SWAP)",
    "OrderCommission": "HistoryDealGetDouble(deal, DEAL_COMMISSION) summed over the deals",
    "OrderComment": "PositionGetString(POSITION_COMMENT)",
    "OrderExpiration": "OrderGetInteger(ORDER_TIME_EXPIRATION)",
    "OrderPrint": "PrintFormat with the position properties",
    "OrdersHistoryTotal": "HistorySelect, then HistoryDealsTotal",
    "IsTradeAllowed": "TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) and MQLInfoInteger(MQL_TRADE_ALLOWED)",
    "IsTradeContextBusy": "nothing: MQL5 has no shared trade context",
    "IsConnected": "TerminalInfoInteger(TERMINAL_CONNECTED)",
    "IsTesting": "MQLInfoInteger(MQL_TESTER)",
    "IsOptimization": "MQLInfoInteger(MQL_OPTIMIZATION)",
    "IsVisualMode": "MQLInfoInteger(MQL_VISUAL_MODE)",
    "IsDemo": "AccountInfoInteger(ACCOUNT_TRADE_MODE)",
    "IsExpertEnabled": "TerminalInfoInteger(TERMINAL_TRADE_ALLOWED)",
    "IsDllsAllowed": "MQLInfoInteger(MQL_DLLS_ALLOWED)",
    "IndicatorCounted": "the prev_calculated argument of OnCalculate",
    "IndicatorBuffers": "#property indicator_buffers",
    "IndicatorShortName": "IndicatorSetString(INDICATOR_SHORTNAME, ...)",
    "IndicatorDigits": "IndicatorSetInteger(INDICATOR_DIGITS, ...)",
    "SetIndexStyle": "PlotIndexSetInteger(i, PLOT_DRAW_TYPE, ...)",
    "SetIndexLabel": "PlotIndexSetString(i, PLOT_LABEL, ...)",
    "SetIndexArrow": "PlotIndexSetInteger(i, PLOT_ARROW, ...)",
    "SetIndexShift": "PlotIndexSetInteger(i, PLOT_SHIFT, ...)",
    "SetIndexDrawBegin": "PlotIndexSetInteger(i, PLOT_DRAW_BEGIN, ...)",
    "SetIndexEmptyValue": "PlotIndexSetDouble(i, PLOT_EMPTY_VALUE, ...)",
    "ObjectSet": "ObjectSetInteger / ObjectSetDouble",
    "ObjectSetText": "ObjectSetString(chart, name, OBJPROP_TEXT, ...)",
    "ObjectGet": "ObjectGetInteger / ObjectGetDouble",
    "ObjectDescription": "ObjectGetString(chart, name, OBJPROP_TEXT)",
    "WindowRedraw": "ChartRedraw",
    "WindowFind": "ChartWindowFind",
    "WindowsTotal": "ChartGetInteger(0, CHART_WINDOWS_TOTAL)",
    "DoubleToStr": "DoubleToString",
    "StrToDouble": "StringToDouble",
    "StrToInteger": "StringToInteger",
    "StrToTime": "StringToTime",
    "TimeToStr": "TimeToString",
    "StringGetChar": "StringGetCharacter",
    "StringSetChar": "StringSetCharacter",
    "CharToStr": "CharToString",
    "TimeHour": "TimeToStruct, then .hour",
    "TimeMinute": "TimeToStruct, then .min",
    "TimeSeconds": "TimeToStruct, then .sec",
    "TimeDay": "TimeToStruct, then .day",
    "TimeMonth": "TimeToStruct, then .mon",
    "TimeYear": "TimeToStruct, then .year",
    "TimeDayOfWeek": "TimeToStruct, then .day_of_week",
    "TimeDayOfYear": "TimeToStruct, then .day_of_year",
    "DayOfWeek": "TimeToStruct(TimeCurrent(), dt), then dt.day_of_week",
    "Hour": "TimeToStruct(TimeCurrent(), dt), then dt.hour",
    "Minute": "TimeToStruct(TimeCurrent(), dt), then dt.min",
    "Seconds": "TimeToStruct(TimeCurrent(), dt), then dt.sec",
    "Day": "TimeToStruct(TimeCurrent(), dt), then dt.day",
    "Month": "TimeToStruct(TimeCurrent(), dt), then dt.mon",
    "Year": "TimeToStruct(TimeCurrent(), dt), then dt.year",
    "DayOfYear": "TimeToStruct(TimeCurrent(), dt), then dt.day_of_year",
}
MQL4_ARRAYS = {"Open": "iOpen", "High": "iHigh", "Low": "iLow", "Close": "iClose", "Time": "iTime", "Volume": "iVolume"}
MQL4_HANDLERS = {"start": "OnTick, OnStart or OnCalculate", "init": "OnInit", "deinit": "OnDeinit"}

# Functions that return an indicator handle in MQL5 (the MQL4 versions returned the value itself).
INDICATORS = ["iAC", "iAD", "iADX", "iADXWilder", "iAlligator", "iAMA", "iAO", "iATR", "iBands", "iBearsPower",
              "iBullsPower", "iBWMFI", "iCCI", "iChaikin", "iCustom", "iDEMA", "iDeMarker", "iEnvelopes",
              "iForce", "iFractals", "iFrAMA", "iGator", "iIchimoku", "iMA", "iMACD", "iMFI", "iMomentum",
              "iOBV", "iOsMA", "iRSI", "iRVI", "iSAR", "iStdDev", "iStochastic", "iTEMA", "iTriX", "iVIDyA",
              "iVolumes", "iWPR"]
COPIES = r"Copy(?:Buffer|Rates|Time|Open|High|Low|Close|TickVolume|RealVolume|Spread|Ticks|TicksRange)"
CTRADE_OPS = (r"(?:Buy|Sell|BuyLimit|BuyStop|SellLimit|SellStop|PositionOpen|PositionModify|PositionClose|"
              r"PositionClosePartial|PositionCloseBy|OrderOpen|OrderModify|OrderDelete)")


# ---------------------------------------------------------------- text preparation
def decode(raw: bytes) -> str:
    """MetaEditor saves UTF-8, UTF-16 or the Windows code page."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw[:3] == b"\xef\xbb\xbf":
        return raw.decode("utf-8-sig")
    if b"\0" in raw[:400]:                                  # UTF-16 without a byte order mark
        return raw.decode("utf-16-be" if raw[:1] == b"\0" else "utf-16-le", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


TOKEN = re.compile(r'//[^\n]*|/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\\n])*"?|\'(?:\\.|[^\'\\\n])*\'?', re.DOTALL)


def blank(text: str) -> str:
    """Replace comments and the inside of literals with spaces; offsets and line numbers stay the same."""
    def sub(m: re.Match) -> str:
        s = m.group()
        if s[0] in "\"'":
            closed = len(s) > 1 and s[-1] == s[0]
            return s[0] + " " * (len(s) - 1 - closed) + (s[0] if closed else "")
        return re.sub(r"[^\n]", " ", s)
    return TOKEN.sub(sub, text)


def drop_mql4_branches(code: str) -> str:
    """Blank the code that only an MQL4 compiler would see (#ifdef __MQL4__, #else of __MQL5__)."""
    out, stack = [], []                                   # stack of: is this branch MQL4-only?
    for line in code.split("\n"):
        m = re.match(r"\s*#\s*(ifdef|ifndef|else|endif)\b\s*(\w*)", line)
        if m:
            word, name = m.groups()
            if word in ("ifdef", "ifndef"):
                mql4 = {"__MQL4__": word == "ifdef", "__MQL5__": word == "ifndef"}.get(name)
                stack.append(mql4)
            elif word == "else" and stack:
                stack[-1] = None if stack[-1] is None else not stack[-1]
            elif word == "endif" and stack:
                stack.pop()
            out.append(line)
            continue
        out.append(" " * len(line) if any(stack) else line)
    return "\n".join(out)


def close_of(code: str, start: int) -> int:
    """Index of the bracket that closes code[start], or -1."""
    pairs = {"(": ")", "{": "}", "[": "]"}
    opener, closer, depth = code[start], pairs[code[start]], 0
    for i in range(start, len(code)):
        if code[i] == opener:
            depth += 1
        elif code[i] == closer:
            depth -= 1
            if depth == 0:
                return i
    return -1


def split_args(code: str, paren: int) -> list[str]:
    end = close_of(code, paren)
    if end < 0:
        return []
    args, depth, cur = [], 0, ""
    for ch in code[paren + 1:end]:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            args.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip() or args:
        args.append(cur.strip())
    return args


def body_of(code: str, name: str) -> tuple[int, int] | None:
    """(start, end) offsets of the body of a function definition called `name`."""
    for m in re.finditer(rf"\b{name}\s*\(", code):
        end = close_of(code, m.end() - 1)
        if end < 0:
            continue
        b = re.match(r"\s*\{", code[end + 1:])
        if b:
            start = end + b.end()
            stop = close_of(code, start)
            return (start, stop if stop > 0 else len(code))
    return None


NOT_TYPES = {"return", "else", "new", "delete", "case", "goto", "do"}
TYPES = r"(?:double|float|int|uint|long|ulong|short|ushort|char|uchar|bool|string|datetime|color)"


@cache
def declared_names(code: str) -> frozenset[str]:
    """Names the program itself defines: macros, functions, methods, variables and parameters."""
    flat = re.sub(r"\s+", " ", code)
    names = set(re.findall(r"# ?define (\w+)", flat))
    for m in re.finditer(r"\b([A-Za-z_]\w*)(?: ?[&*] ?| )(?:\w+ ?:: ?)?([A-Za-z_]\w*)(?= ?[(=;,)\[:])", flat):
        if m.group(1) not in NOT_TYPES:
            names.add(m.group(2))
    for m in re.finditer(rf"\b{TYPES} ([^;(){{}}]*),([^;(){{}}]*);", flat):      # double Ask, Bid;
        names.update(re.findall(r"(?:^|,) ?(\w+)", m.group(1) + "," + m.group(2)))
    for m in re.finditer(r"\benum\b[^{;]*\{([^}]*)\}", flat):
        names.update(re.findall(r"(?:^|,) ?(\w+)", m.group(1)))
    return frozenset(names)


# ---------------------------------------------------------------- one source file plus its local includes
class Source:
    def __init__(self, path: Path, name: str | None = None, text: str | None = None):
        self.path = path
        self.name = name or str(path)
        if text is None:
            self.text, self.code = load(path.resolve())
        else:
            self.text, self.code = text, drop_mql4_branches(blank(text))
        self.findings: list[Finding] = []
        self.seen: set[tuple[int, str]] = set()

    def line(self, pos: int) -> int:
        return self.code.count("\n", 0, pos) + 1

    def add(self, pos: int, level: str, rule: str, text: str) -> None:
        key = (self.line(pos), rule)
        if key not in self.seen:
            self.seen.add(key)
            self.findings.append(Finding(self.name, key[0], level, rule, text))


# Folders of MetaQuotes' standard library: not followed, because its own checks would hide missing ones.
STDLIB = {"arrays", "canvas", "chartobjects", "charts", "controls", "expert", "files", "generic", "graphics",
          "indicators", "math", "object.mqh", "movingaverages.mqh", "opencl", "stdliberr.mqh", "strings", "tools",
          "trade", "virtualkeys.mqh", "winapi"}
INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]+(?:"([^"\n]+)"|<([^>\n]+)>)', re.MULTILINE)


@cache
def load(path: Path) -> tuple[str, str]:
    """(text, code without comments and MQL4-only branches) of one file."""
    text = decode(path.read_bytes())
    return text, drop_mql4_branches(blank(text))


def find_include(path: Path, quoted: str, angled: str) -> Path | None:
    name = (quoted or angled).strip().replace("\\", "/")
    if quoted:
        options = [path.parent / name]
    elif name.split("/")[0].lower() in STDLIB:
        return None
    else:
        options = [folder / "Include" / name for folder in path.resolve().parents]
    for inc in options:
        try:
            if inc.is_file():
                return inc.resolve()
        except OSError:
            continue
    return None


def program_parts(src: Source) -> list[str]:
    """Code of the file and of every project file it includes, for 'is it done anywhere' checks."""
    parts, seen, todo = [src.code], {src.path.resolve()}, [(src.path, src.text)]
    while todo:
        path, text = todo.pop()
        for m in INCLUDE.finditer(text):
            inc = find_include(path, m.group(1) or "", m.group(2) or "")
            if inc and inc not in seen:
                seen.add(inc)
                inc_text, inc_code = load(inc)
                parts.append(inc_code)
                todo.append((inc, inc_text))
    return parts


# ---------------------------------------------------------------- rules
def statement_start(code: str, pos: int) -> bool:
    """True when the expression at pos starts a statement, so its result is thrown away."""
    before = code[:pos].rstrip()
    if not before or before[-1] in ";{}":
        return True
    if re.search(r"(?:\belse|\bdo)$", before):
        return True
    if before[-1] == ")":                                  # if(...) call();   for(...) call();
        depth = 0
        for i in range(len(before) - 1, -1, -1):
            depth += (before[i] == ")") - (before[i] == "(")
            if depth == 0:
                return re.search(r"\b(?:if|for|while|switch)\s*$", before[:i]) is not None
    return False


def check_mql4(src: Source, own: set[str]) -> None:
    code = src.code
    hits: dict[str, list[int]] = {}
    for name in MQL4_CALLS:
        if name in own:
            continue
        for m in re.finditer(rf"(?<![\w.])(?<!::){name}\s*\(", code):
            hits.setdefault(name, []).append(m.start())
    for name in MQL4_VARS:
        if name in own:
            continue
        for m in re.finditer(rf"(?<![\w.#])(?<!::){name}\b(?!\s*\()", code):
            hits.setdefault(name, []).append(m.start())
    for name in MQL4_ARRAYS:
        if name in own:
            continue
        for m in re.finditer(rf"(?<![\w.])(?<!::){name}\s*\[", code):
            hits.setdefault(name + "[]", []).append(m.start())
    for name, at in hits.items():
        lines = sorted({src.line(p) for p in at})
        more = f" (also lines {', '.join(map(str, lines[1:6]))}{', ...' if len(lines) > 6 else ''})" if lines[1:] else ""
        new = (f"{MQL4_ARRAYS[name[:-2]]}(_Symbol, _Period, i) or the matching Copy function" if name.endswith("[]")
               else MQL4_CALLS.get(name) or MQL4_VARS[name])
        src.add(at[0], "error", f"mql4-{name}", f"{name} is MQL4; in MQL5 use {new}{more}")
    for old, new in MQL4_HANDLERS.items():
        for m in re.finditer(rf"^[ \t]*(?:int|void)\s+{old}\s*\(\s*(?:void)?\s*\)\s*\{{", code, re.MULTILINE):
            if code.count("{", 0, m.start()) != code.count("}", 0, m.start()):
                continue                                     # a class method with that name
            src.add(m.start(), "error", "mql4-handler",
                    f"{old}() is the MQL4 entry point; the MQL5 terminal calls {new} instead, so this never runs")
    if "OrderSend" not in own:
        for m in re.finditer(r"(?<![\w.])OrderSend\s*\(", code):
            n = len(split_args(code, m.end() - 1))
            if n > 2:
                src.add(m.start(), "error", "mql4-ordersend",
                        f"OrderSend with {n} arguments is MQL4; MQL5 takes (MqlTradeRequest, MqlTradeResult) or use CTrade")
    if "OrderSelect" not in own:
        for m in re.finditer(r"(?<![\w.])OrderSelect\s*\(", code):
            if len(split_args(code, m.end() - 1)) > 1:
                src.add(m.start(), "error", "mql4-orderselect",
                        "OrderSelect(index, mode) is MQL4; loop PositionsTotal() with PositionGetTicket(i) for open "
                        "trades and HistorySelect + HistoryDealGetTicket(i) for closed ones")


NOT_A_READ = r"(?!INVALID_HANDLE\b|WRONG_VALUE\b|-\s*1\b|0\s*[;)&|?:]|\s)"          # x < 0, x == -1, x != INVALID_HANDLE
HANDLE_TEXT = ("{} returns an indicator handle (10, 11, ...), not a price; this compiles but the number is meaningless. "
               "Create the handle in OnInit and read it with CopyBuffer")


def list_names(text: str) -> list[str]:
    """Names in a declarator list such as ' *a, b=1, c[5]'."""
    parts, depth, cur = [], 0, ""
    for ch in text + ",":
        depth += (ch in "([{") - (ch in ")]}")
        if ch == "," and depth <= 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return [m.group(1) for p in parts if (m := re.match(r"[\s*&]*([A-Za-z_]\w*)", p))]


def check_indicator_use(src: Source, prog: str, own: set[str]) -> None:
    code = src.code
    ind = r"(?:" + "|".join(n for n in [*INDICATORS, "IndicatorCreate"] if n not in own) + r")"    # not the EA's own wrappers
    call = rf"(?:\(\s*(?:double|float)\s*\)\s*)?({ind})\s*\("
    reals: set[str] = set()
    for m in re.finditer(r"\b(?:double|float)\s+([^;(){}]*(?:\([^;{}]*)?)[;{]", code):
        reals.update(list_names(m.group(1)))
    others = {n for m in re.finditer(r"\b(?:int|long|uint|ulong|short|bool)\s+([^;(){}]*)[;)]", code)
              for n in list_names(m.group(1))}
    for m in re.finditer(rf"(?<![\w.])(\w+)(?:\s*\[[^\]\n]*\])?\s*=\s*{call}", code):
        if m.group(1) in reals - others:
            src.add(m.start(2), "error", "handle-as-value", HANDLE_TEXT.format(m.group(2)))
    for m in re.finditer(r"\b(?:double|float)\s+(?:\w+\s*::\s*)?\w+\s*\(", code):
        end = close_of(code, m.end() - 1)
        b = re.match(r"\s*(?:const\s*)?\{", code[end + 1:]) if end > 0 else None
        if b:
            start = end + b.end()
            for r in re.finditer(rf"\breturn\s*\(?\s*{call}", code[start:close_of(code, start)]):
                src.add(start + r.start(1), "error", "handle-as-value", HANDLE_TEXT.format(r.group(1)))
    for m in re.finditer(rf"(?<![\w.])({ind})\s*\(", code):
        end = close_of(code, m.end() - 1)
        after = end > 0 and re.match(rf"\s*(?:[<>]=?|[!=]=|[-+*/])\s*{NOT_A_READ}", code[end + 1:end + 60])
        before = re.search(r"([\w.\])]+)\s*(?:[<>]=?|[!=]=|[-+*/])\s*$", code[max(0, m.start() - 80):m.start()])
        if after or (before and before.group(1) not in {"0", "1", "INVALID_HANDLE", "WRONG_VALUE", "return"}):
            src.add(m.start(), "error", "handle-as-value", HANDLE_TEXT.format(m.group(1)))
    for handler in ("OnTick", "OnCalculate", "OnTimer"):
        span = body_of(code, handler)
        for m in re.finditer(rf"(?<![\w.])({ind})\s*\(", code[span[0]:span[1]]) if span else ():
            src.add(span[0] + m.start(), "warning", "handle-in-loop",
                    f"{m.group(1)} is called inside {handler}: create the handle once in OnInit and only CopyBuffer here")
    for m in re.finditer(rf"(?<![\w.])({COPIES})\s*\(", code):
        if statement_start(code, m.start()):
            src.add(m.start(), "warning", "copy-unchecked",
                    f"{m.group(1)} result ignored: it returns -1 or fewer bars while data loads, and the array keeps old "
                    "or no values")
    m = re.search(rf"(?<![\w.]){ind}\s*\(", code)
    if m and not re.search(r"\b(?:INVALID_HANDLE|WRONG_VALUE)\b|[<>!=]=\s*-?\s*[01]\b|[<>]\s*0\b|\b0\s*[<>]", prog):
        src.add(m.start(), "warning", "handle-unchecked", "no indicator handle is compared with INVALID_HANDLE")


def send_pattern(prog: str) -> str:
    """Regex for every call that sends a trade request: OrderSend, CTrade objects and classes derived from CTrade."""
    derived = set(re.findall(r"\bclass\s+(\w+)\s*:\s*(?:public|protected|private)\s+CTrade\b", prog))
    kinds = "|".join(["CTrade", *map(re.escape, sorted(derived))])
    names: set[str] = set()
    for m in re.finditer(rf"\b(?:{kinds})\b(\s*[*&]?\s*[A-Za-z_][^;(){{}}]*)[;(){{]", prog):
        names.update(list_names(m.group(1)))
    names -= derived | {"CTrade", "public"}
    out = [r"(?<![\w.])OrderSend(?:Async)?\s*\("]
    if names:
        out.append(rf"\b(?:{'|'.join(map(re.escape, sorted(names)))})\s*(?:\[[^\]\n]*\]\s*)?\.\s*{CTRADE_OPS}\s*\(")
    if derived:                                                      # calls to inherited methods inside the class
        out.append(rf"(?<![\w.:]){CTRADE_OPS}\s*\((?![^;{{]*\)\s*(?:const\s*)?\{{)")
    return "(?:" + "|".join(out) + ")"


def block_after(code: str, pos: int) -> str:
    """The statement or { block } that starts at pos."""
    b = re.match(r"\s*\{", code[pos:])
    if b:
        start = pos + b.end() - 1
        stop = close_of(code, start)
        return code[start:stop + 1 if stop > 0 else len(code)]
    depth = 0
    for i in range(pos, len(code)):
        depth += (code[i] in "({") - (code[i] in ")}")
        if code[i] in ";}" and depth <= 0:
            return code[pos:i + 1]
    return code[pos:]


LIMITED = re.compile(r"\+\+|--|[-+]=|GetTickCount|GetMicrosecondCount|Time(?:Current|Local|TradeServer)|[<>]")


def check_loops(src: Source, prog: str, send: str) -> None:
    code = src.code
    for m in re.finditer(r"\bwhile\s*\(|\bfor\s*\(\s*;\s*;\s*\)", code):
        if m.group().startswith("for"):
            cond, after = "true", m.end()
        else:
            end = close_of(code, m.end() - 1)
            if end < 0:
                continue
            cond, after = code[m.end():end], end + 1
        before = code[:m.start()].rstrip()
        body = block_after(code, after)
        if before.endswith("}") and re.match(r"\s*;", code[after:]):           # do { ... } while(cond);
            depth = 0
            for i in range(len(before) - 1, -1, -1):
                depth += (before[i] == "}") - (before[i] == "{")
                if depth == 0:
                    body = before[i:] if re.search(r"\bdo\s*$", before[:i]) else ""
                    break
        if re.search(send, cond + body) and not LIMITED.search(cond + body):
            src.add(m.start(), "error", "retry-loop",
                    "orders are sent in a loop with no attempt limit: a permanent error (no money, market closed) floods "
                    "the server. Retry a fixed number of times and only for requote / price-changed codes")
    totals = set(re.findall(r"\b(\w+)\s*=\s*(?:PositionsTotal|OrdersTotal)\s*\(", code))
    limit = "|".join([r"(?:PositionsTotal|OrdersTotal)\s*\(", *(re.escape(t) + r"\b" for t in sorted(totals))])
    for m in re.finditer(r"\bfor\s*\(", code):
        end = close_of(code, m.end() - 1)
        head = code[m.end():end]
        if end < 0 or not re.search(rf"<=?\s*(?:{limit})", head) or not re.search(r"\+\+|\+=", head.split(";")[-1]):
            continue
        body = block_after(code, end + 1)
        close = re.search(r"\b(?:PositionClose|OrderDelete)\s*\(", body)
        picks = re.search(r"\b(?:PositionGet(?:Ticket|Symbol)|OrderGetTicket|SelectByIndex)\s*\(", body)
        if close and picks and not re.search(r"\bbreak\b|\breturn\b|--", body[close.end():]):
            src.add(m.start(), "error", "forward-close-loop",
                    "positions are closed while counting upwards: each close shifts the list and the next one is skipped. "
                    "Loop from PositionsTotal()-1 down to 0")


def check_filling(src: Source, prog: str) -> None:
    code = src.code
    modes = set(re.findall(r"\b(\w+)\s*=\s*[^;=]*\bSYMBOL_FILLING_MODE\s*\)\s*;", code))
    flag = r"(?:SYMBOL_FILLING_MODE\s*\)" + "".join(rf"|\b{re.escape(n)}\b" for n in sorted(modes)) + ")"
    for m in re.finditer(rf"{flag}\s*(?:[!=]=|&)\s*\(?\s*(?:\(\w+\)\s*)?(ORDER_FILLING_\w+)|"
                         rf"\(\s*(ENUM_ORDER_TYPE_FILLING)\s*\)\s*{flag}|"
                         r"\(\s*(ENUM_ORDER_TYPE_FILLING)\s*\)\s*SymbolInfoInteger\s*\([^;)]*SYMBOL_FILLING_MODE", code):
        src.add(m.start(), "error", "filling-enum-mix",
                "SYMBOL_FILLING_MODE is a bit mask of SYMBOL_FILLING_* flags (FOK=1, IOC=2) but ORDER_FILLING_* uses other "
                "numbers (FOK=0, IOC=1): this picks the wrong mode")
    m = re.search(r"(?:type_filling\s*=\s*|SetTypeFilling\s*\(\s*)(ORDER_FILLING_(?:FOK|IOC|BOC))", code)
    if m and not re.search(r"SYMBOL_FILLING_(?:MODE|FOK|IOC|BOC)|SetTypeFillingBySymbol|\bOrderCheck\s*\(", prog):
        src.add(m.start(), "warning", "filling-hardcoded",
                f"{m.group(1)} is hard-coded: brokers that do not allow it reject every order with 10030. Use "
                "SetTypeFillingBySymbol or test SYMBOL_FILLING_MODE")


def check_trading(src: Source, prog: str) -> None:
    code = src.code
    send = send_pattern(prog)
    calls = list(re.finditer(send, code))
    is_entry = src.path.suffix.lower() == ".mq5"
    if not (calls or (is_entry and re.search(send, prog))):
        return
    first = calls[0].start() if calls else 0                         # 0: the trade calls are in an include
    if re.search(r"#\s*property\s+indicator_(?:buffers|plots|chart_window|separate_window)", code):
        src.add(first, "error", "trade-in-indicator", "indicators cannot send trade orders; move this to an Expert Advisor")
    check_loops(src, prog, send)
    check_filling(src, prog)
    for m in calls:
        if statement_start(code, m.start()) and not re.search(r"\bResultRetcode\b|\.\s*retcode\b", code[m.end():m.end() + 500]):
            src.add(m.start(), "warning", "result-ignored",
                    "trade call result ignored: read ResultRetcode() (CTrade) or result.retcode after every request")
    for m in re.finditer(r"\b(\w+)\s*\.\s*retcode\s*[!=]=\s*(?:TRADE_RETCODE_DONE|10009)\b", code):
        kinds = re.findall(rf"\bMqlTrade(CheckResult|Result)\s*&?\s*{re.escape(m.group(1))}\b", code[:m.start()])
        if kinds and kinds[-1] == "CheckResult":                     # the nearest declaration above decides
            src.add(m.start(), "error", "ordercheck-code",
                    "OrderCheck reports success as retcode 0, not TRADE_RETCODE_DONE (10009): this test always takes the "
                    "failure branch")
    for m in re.finditer(r"\bNormalizeDouble\s*\(", code):
        args = split_args(code, m.end() - 1)
        if (len(args) == 2 and re.fullmatch(r"[0-3]", args[1]) and re.search(r"lot|vol(?!at)", args[0], re.IGNORECASE)
                and not re.search(r"floor", args[0], re.IGNORECASE)):
            src.add(m.start(), "warning", "lot-rounding",
                    "NormalizeDouble on a volume assumes a fixed lot step and can round risk up; use "
                    "MathFloor(lots / step) * step with SYMBOL_VOLUME_STEP")
    m = re.search(r"(?<![\w.])OrdersTotal\s*\(", code)
    if m and not re.search(r"\bOrderGetTicket\s*\(|\bCOrderInfo\b", prog):
        src.add(m.start(), "warning", "orders-total",
                "OrdersTotal() counts only PENDING orders in MQL5; open trades are PositionsTotal(). A ported "
                "'if(OrdersTotal()==0) buy' can open a new position on every tick")
    if is_entry:
        check_missing(src, prog, first)


def check_missing(src: Source, prog: str, first: int) -> None:
    """Checks that a complete EA needs somewhere in the program."""
    def missing(pattern: str, rule: str, text: str) -> None:
        if not re.search(pattern, prog):
            src.add(first, "warning", rule, text)
    missing(r"\bResultRetcode\b|\.\s*retcode\b", "no-retcode",
            "the program never reads a trade return code: a true result does not prove execution; success is retcode "
            "10009 or 10010 (10008 for pending orders)")
    missing(r"SetExpertMagicNumber|\.\s*magic\s*=", "no-magic",
            "orders carry no magic number, so the EA cannot tell its trades from manual ones or other EAs")
    if re.search(r"\bPositionsTotal\s*\(", prog):
        missing(r"POSITION_MAGIC|\.\s*Magic\s*\(", "no-magic-filter",
                "positions are counted or looped without checking POSITION_MAGIC: the EA may act on trades it does not own")
    missing(r"SYMBOL_VOLUME_(?:MIN|STEP)|\bLotsMin\b|\bLotsStep\b", "no-volume-check",
            "volume is never checked against SYMBOL_VOLUME_MIN / MAX / STEP (retcode 10014, and a Market validation check)")
    missing(r"SYMBOL_TRADE_STOPS_LEVEL|\bStopsLevel\b", "no-stops-level",
            "stop distances are never checked against SYMBOL_TRADE_STOPS_LEVEL (retcode 10016)")
    missing(r"\bOrderCalcMargin\b|\bOrderCheck\b|ACCOUNT_MARGIN_FREE|\bFreeMargin\w*", "no-margin-check",
            "free margin is never checked before sending (retcode 10019, and a Market validation check)")
    m = re.search(r"(?<![\w.])PositionSelect\s*\(", src.code)
    if m and "ACCOUNT_MARGIN_MODE" not in prog:
        src.add(m.start(), "info", "position-select",
                "PositionSelect(symbol) returns only one position on hedging accounts; loop with PositionGetTicket there")


def check_lifecycle(src: Source, prog: str) -> None:
    code = src.code
    m = re.search(r"\bEventSet(?:Millisecond)?Timer\s*\(", code)
    if m and "EventKillTimer" not in prog:
        src.add(m.start(), "warning", "timer-leak", "EventSetTimer without EventKillTimer in OnDeinit")
    is_ind = re.search(r"#\s*property\s+indicator_(?:buffers|plots|chart_window|separate_window)", code)
    m = re.search(r"(?<![\w.])WebRequest\s*\(", code)
    if m and is_ind:
        src.add(m.start(), "error", "webrequest-indicator", "WebRequest cannot be called from an indicator (error 4014)")
    elif m and not re.search(r"MQL_TESTER", prog):
        src.add(m.start(), "info", "webrequest-tester",
                "WebRequest does not run in the Strategy Tester; guard it with MQLInfoInteger(MQL_TESTER) so tests do not "
                "silently follow the error path")
    for m in re.finditer(r"\bSetIndexBuffer\s*\(", code):
        args = split_args(code, m.end() - 1)
        if len(args) > 1 and re.search(rf"\bArraySetAsSeries\s*\(\s*{re.escape(args[1])}\s*,\s*true", code[:m.start()]):
            src.add(m.start(), "error", "series-before-buffer",
                    f"SetIndexBuffer resets the direction of {args[1]}: call ArraySetAsSeries after SetIndexBuffer, not before")
    if is_ind:
        span = body_of(code, "OnCalculate")
        if span and "prev_calculated" not in code[span[0]:span[1]]:
            src.add(span[0], "warning", "full-recalc",
                    "OnCalculate never uses prev_calculated: the whole history is recalculated on every tick")
        if re.search(r"indicator_buffers\s+[1-9]", code) and "SetIndexBuffer" not in prog:
            src.add(is_ind.start(), "error", "no-index-buffer", "indicator_buffers is set but SetIndexBuffer is never called")
    m = re.search(r'^[ \t]*#\s*import\s+"', code, re.MULTILINE)
    if m and re.search(r'^[ \t]*#\s*import\s+"[^"\n]+\.dll"', src.text, re.MULTILINE | re.IGNORECASE):
        src.add(m.start(), "info", "dll-import", "DLL imports are not allowed in MQL5 Market products or on MetaTrader VPS")


def lint(src: Source) -> list[Finding]:
    parts = program_parts(src)
    prog = "\n".join(parts)
    own = set().union(*map(declared_names, parts))
    check_mql4(src, own)
    check_indicator_use(src, prog, own)
    check_trading(src, prog)
    check_lifecycle(src, prog)
    return sorted(src.findings, key=lambda f: (f.line, LEVELS.index(f.level), f.rule))


# ---------------------------------------------------------------- MetaEditor log
LOG_LINE = re.compile(r"^(?P<file>.*?)\((?P<line>\d+),(?P<col>\d+)\)\s*:\s*(?P<level>error|warning)\s+(?P<num>\d+):\s*(?P<text>.*)$")
LOG_CPU = re.compile(r"cpu='([^']+)'")
LOG_RESULT = re.compile(r"Result:?\s+(\d+)\s+errors?,\s+(\d+)\s+warnings?", re.IGNORECASE)


def read_log(text: str) -> tuple[list[dict], int, int]:
    rows = [m.groupdict() for line in text.splitlines() if (m := LOG_LINE.match(line.strip()))]
    totals = LOG_RESULT.findall(text)
    if not totals:
        raise ValueError("no 'Result: N errors, M warnings' line: the compile did not finish, or this is not a MetaEditor log")
    return rows, sum(int(a) for a, _ in totals), sum(int(b) for _, b in totals)


# ---------------------------------------------------------------- self-test
BAD_EA = r'''#include <Trade\Trade.mqh>
CTrade trade;
void OnTick()
  {
   double ma = iMA(_Symbol,PERIOD_H1,20,0,MODE_SMA,PRICE_CLOSE);
   double buf[];
   CopyBuffer(5,0,0,1,buf);
   if(Ask > ma) // Bid in a comment is fine
      while(!trade.Buy(NormalizeDouble(lots,2))) Sleep(100);
   Print("AccountBalance() in a string is fine");
   for(int i=0;i<PositionsTotal();i++)
     {
      ulong t=PositionGetTicket(i);
      trade.PositionClose(t);
     }
   if((int)SymbolInfoInteger(_Symbol,SYMBOL_FILLING_MODE)==ORDER_FILLING_FOK) Print("x");
   OrderSend(Symbol(),OP_BUY,0.1,Ask,3,0,0);
  }
'''
GOOD_EA = r'''#include <Trade\Trade.mqh>
CTrade trade;
int h=INVALID_HANDLE;
int OnInit()
  {
   trade.SetExpertMagicNumber(42);
   trade.SetTypeFillingBySymbol(_Symbol);
   h=iMA(_Symbol,_Period,20,0,MODE_SMA,PRICE_CLOSE);
   return h==INVALID_HANDLE ? INIT_FAILED : INIT_SUCCEEDED;
  }
void OnTick()
  {
   double b[1];
   if(CopyBuffer(h,0,1,1,b)!=1) return;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick)) return;
   double step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
   double lots=MathFloor(0.1/step)*step, margin=0;
   long lvl=SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL);
   if(!OrderCalcMargin(ORDER_TYPE_BUY,_Symbol,lots,tick.ask,margin)) return;
   for(int i=PositionsTotal()-1;i>=0;i--)
      if(PositionGetTicket(i)>0 && PositionGetInteger(POSITION_MAGIC)==42) return;
   if(!trade.Buy(lots) || trade.ResultRetcode()!=TRADE_RETCODE_DONE)
      Print(trade.ResultRetcodeDescription());
  }
#ifdef __MQL4__
void old() { double x=Ask; RefreshRates(); }
#endif
'''
INDICATOR = '''#property indicator_chart_window
#property indicator_buffers 1
int OnCalculate(const int rates_total,const int prev,const int begin,const double &price[])
  { WebRequest("GET",u,h,1,d,r,o); return rates_total; }
'''


def self_test() -> None:
    def rules(text: str, name: str = "t.mq5") -> dict[str, int]:
        return {f.rule: f.line for f in lint(Source(Path(name), text=text))}

    bad = rules(BAD_EA)
    for rule, line in {"handle-as-value": 5, "handle-in-loop": 5, "copy-unchecked": 7, "mql4-Ask": 8, "retry-loop": 9,
                       "lot-rounding": 9, "forward-close-loop": 11, "filling-enum-mix": 16, "mql4-ordersend": 17,
                       "no-retcode": 9}.items():
        assert bad.get(rule) == line, (rule, line, bad.get(rule))
    assert "mql4-Bid" not in bad and "mql4-AccountBalance" not in bad, bad
    assert rules(GOOD_EA) == {}, rules(GOOD_EA)
    ind = rules(INDICATOR)
    assert {"webrequest-indicator", "full-recalc", "no-index-buffer"} <= set(ind), ind
    # the program's own helper named like an MQL4 function is not an MQL4 call
    assert "mql4-DayOfWeek" not in rules("int DayOfWeek(datetime t) { return 1; }\nvoid OnStart(){ int d=DayOfWeek(0); }")
    assert "mql4-handler" in rules("int start() { return 0; }")
    chk = rules("MqlTradeCheckResult c; void OnStart(){ if(OrderCheck(r,c) && c.retcode==TRADE_RETCODE_DONE) OrderSend(r,s); }")
    assert "ordercheck-code" in chk, chk
    assert "series-before-buffer" in rules("int OnInit(){ ArraySetAsSeries(b,true); SetIndexBuffer(0,b,INDICATOR_DATA); return 0; }")
    assert "series-before-buffer" not in rules("int OnInit(){ SetIndexBuffer(0,b); ArraySetAsSeries(b,true); return 0; }")
    assert read_log("f : information: result 0 errors, 2 warnings, 10 ms elapsed")[1:] == (0, 2)     # /s syntax check
    head = "CTrade *a, trade; void OnTick(){ "
    for body, rule, expected in [
        ("while(!trade.Buy(1));", "retry-loop", True), ("while(!a.Buy(1)) Sleep(1);", "retry-loop", True),
        ("bool ok=false; while(!ok){ ok=trade.Buy(1); }", "retry-loop", True),
        ("while(true){ if(trade.Sell(1)) break; }", "retry-loop", True),
        ("int n=0; while(!trade.Buy(1) && n<3) n++;", "retry-loop", False),
        ("int n=0; do { n++; } while(n<3 && !trade.Buy(1));", "retry-loop", False),
        ("int n=PositionsTotal(); for(int i=0;i<n;i++) trade.PositionClose(PositionGetTicket(i));", "forward-close-loop", True),
        ("for(int i=0;i<PositionsTotal();i++) { if(trade.PositionClose(PositionGetTicket(i))) break; }",
         "forward-close-loop", False),
        ("double x=0, y=iMA(s,t,9,0,m,p); trade.Buy(y);", "handle-as-value", True),
        ("if(ask > iMA(s,t,9,0,m,p)) trade.Buy(1);", "handle-as-value", True),
        ("if(iMA(s,t,9,0,m,p) == -1) return; trade.Buy(1);", "handle-as-value", False),
        ("long f=SymbolInfoInteger(s,SYMBOL_FILLING_MODE); if(f==ORDER_FILLING_IOC) trade.Buy(1);", "filling-enum-mix", True),
        ("if(OrdersTotal()==0) trade.Buy(1);", "orders-total", True),
        ("trade.Buy(NormalizeDouble(volatility,2));", "lot-rounding", False),
        ("trade.Buy(NormalizeDouble(MathFloor(lots/step)*step,2));", "lot-rounding", False),
    ]:
        assert (rule in rules(head + body + " }")) is expected, (rule, body)
    assert "handle-as-value" in rules("double F() { return iATR(_Symbol,_Period,14); }")
    assert "handle-as-value" not in rules("double iATR(string s) { return 1; } void F() { double x=iATR(_Symbol); }")
    assert "retry-loop" in rules("class T : public CTrade { void Z() { while(!Sell(1)); } };")
    assert "mql4-handler" not in rules("class S\n  {\n   void init()\n     { }\n  };")
    assert "mql4-Ask" not in rules("enum E { Bid, Ask }; void F() { E e=Ask; }")
    assert "mql4-Ask" in rules("void F() { double z=d>0?1:Ask; }") and "mql4-Close[]" in rules("void F() { double z=Close[1]; }")
    assert decode("int x;".encode("utf-16-le")) == "int x;"
    assert blank('a="x//y"; // z') == 'a="    ";     '
    rows, errs, warns = read_log("C:\\x\\t1.mq5(9,13) : error 256: undeclared identifier 'Ask'\nResult: 1 errors, 1 warnings")
    assert (errs, warns, rows[0]["line"], rows[0]["num"]) == (1, 1, "9", "256")
    try:
        read_log("hello")
    except ValueError:
        pass
    else:
        raise AssertionError("a log without a result line must not pass")
    assert decode("é".encode("utf-16")) == "é" and decode("é".encode("cp1252")) == "é"
    print("mql5_lint self-test passed")


# ---------------------------------------------------------------- command line
def collect(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob("*") if f.suffix.lower() in SUFFIXES and f.is_file())
        elif p.suffix.lower() in SUFFIXES:
            files.append(p)
        else:
            raise ValueError(f"{p}: expected a .mq5 or .mqh file, or a folder")
    if not files:
        raise ValueError("no .mq5 or .mqh files found")
    return files


def run_check(paths: list[str], strict: bool) -> int:
    count = dict.fromkeys(LEVELS, 0)
    files = collect(paths)
    for path in files:
        for f in lint(Source(path)):
            count[f.level] += 1
            print(f"{f.file}:{f.line}: {f.level} [{f.rule}] {f.text}")
    print(f"{len(files)} file(s): {count['error']} errors, {count['warning']} warnings, {count['info']} notes")
    return 1 if count["error"] or (strict and count["warning"]) else 0


def run_log(path: str) -> int:
    text = decode(Path(path).read_bytes())
    rows, errors, warnings = read_log(text)
    for r in rows:
        print(f"{r['file']}:{r['line']}:{r['col']}: {r['level']} {r['num']}: {r['text']}")
    print(f"compile {'FAILED' if errors else 'ok'}: {errors} errors, {warnings} warnings")
    other = sorted(set(LOG_CPU.findall(text)) - {"X64 Regular"})
    if other:
        print(f"note: built for {', '.join(other)}; the MQL5 Market accepts only X64 Regular, and a computer without these "
              "instructions cannot run it")
    return 1 if errors else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="MQL5 source checks and MetaEditor log reader")
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="check .mq5/.mqh files or folders")
    c.add_argument("paths", nargs="+")
    c.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    lg = sub.add_parser("log", help="read a MetaEditor /log file (the editor's exit code is not reliable)")
    lg.add_argument("file")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return 0
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    try:
        if a.cmd == "check":
            return run_check(a.paths, a.strict)
        if a.cmd == "log":
            return run_log(a.file)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())

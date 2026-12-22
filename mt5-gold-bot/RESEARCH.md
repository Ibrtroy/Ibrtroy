# بوت ذهب XAUUSD على MT5: تحليل الفيديوهات + أدوات Claude (MCP / skills / plugins)

تاريخ البحث: 2026-12-18. النجوم والتواريخ من GitHub API في نفس اليوم.

## 1. ماذا تُظهر الفيديوهات التسعة فعلاً

| # | ما يظهر | الملاحظة |
|---|---|---|
| 1، 3، 4، 5 | MT5 على الكمبيوتر + تطبيق الجوال، شارت M1، أسهم دخول وخروج كثيفة | صفقات متعددة مفتوحة في نفس الاتجاه في نفس الوقت |
| 2 | 8 صفقات buy بحجم 0.15 فُتحت في 14:06 بفارق ثوانٍ، Balance 1,049 و Equity 1,787 | **basket**: سلة صفقات تُغلق معاً عند هدف ربح |
| 6، 7، 8 | تطبيق وسيط بحساب "Real MT5 Standard"، **نفس رقم الحساب في الثلاثة**، الرصيد 13 إلى 62$ و 50 إلى 83$ و 51 إلى 103$ في دقائق، بلوتات 0.01 إلى 0.03 | مقاطع قصيرة منتقاة من نفس الحساب، بلا تاريخ كامل |
| 9 | XAUUSDm (لاحقة حسابات Exness)، الرصيد من 2.42$ إلى 19,899$، اللوت من 0.01 إلى 1 إلى 10 إلى 50، و Margin يظهر 0.01 | رافعة غير محدودة + **تصعيد اللوت**، وتظهر خسائر عائمة -1,555 و -690 |

**الآلية المشتركة [تحليل]:** scalping على M1 بسلة صفقات (basket/grid)، وإغلاق جماعي عند هدف ربح، وفي بعضها تصعيد حجم (martingale) مع رافعة عالية جداً.

**لماذا لا تُقبل كدليل:**
- لا يوجد في أي فيديو سجل كامل (History) ولا رابط تحقق مستقل (Myfxbook / MQL5 Signals / FX Blue).
- 2.42$ إلى 19,899$ = ×8,222. لو تكرر هذا لكان أكبر صندوق في العالم. التفسير الأرجح: انحياز البقاء (تُنشر المقاطع الرابحة فقط) مع رافعة تجعل الحساب يتضاعف أو يُصفّر.
- منحنى basket/martingale النموذجي: أرباح صغيرة متكررة لأسابيع، ثم خسارة واحدة تمسح الحساب. هذا ما لا يظهر في مقطع مدته 30 إلى 90 ثانية.
- الحكم: الآلية قابلة للبناء، والأرباح المعروضة **[غير مثبتة]**.

**ما نبنيه بدلاً منها:** نفس "الشكل" (دخول سريع على M1، سلة، إغلاق جماعي آلي) بحدود صلبة: لا martingale افتراضياً، وسقف لعدد صفقات السلة، و equity stop يُغلق الكل، وحد خسارة يومي. ثم اختبار real-ticks قبل أي حساب حقيقي.

## 2. MCP servers (ربط Claude بـ MT5)

| الدور | المشروع | ★ | الرخصة | يعمل على | التقييم |
|---|---|---|---|---|---|
| **رسمي من MetaQuotes** | MCP مدمج في MetaEditor/MT5 (خادم `metaeditor` للكود والترجمة، و `terminal` للأوامر والحساب) | رسمي | - | Windows | [مؤكد T1](https://www.metatrader5.com/en/metaeditor/help/mcp_and_ai/capabilities.md). الأساس على الـ VPS. `terminal` يضع صفقات: demo فقط في البداية |
| تطوير واختبار على Linux | masdevid/mt5-quant | 59 | MIT | macOS/Linux (Wine) | 89 أداة: compile، backtest، تحليل الصفقات، optimization. **يمكن تشغيله هنا في السحابة** |
| تطوير واختبار | PHUICMT/mcp-mt5 | 20 | MIT | Windows | compile → deploy → Strategy Tester → قراءة التقرير. بلا تداول حي |
| تطوير على Wine | CtpN3m01/mcp-metaeditor | 6 | - | Linux/Windows | بديل أصغر لـ mt5-quant |
| تداول ومراقبة | ariadng/metatrader-mcp-server | 882 | MIT | Windows | الأكثر استخداماً. للمراقبة والأوامر اليدوية من Claude |
| تداول | Qoyyuum/mcp-metatrader5-server | 253 | بلا رخصة | Windows | بديل |
| بحث وتحليل | emerzon/mtdata-mcp | 26 | MIT | Windows | 80+ أداة: forecasting، regimes، patterns |
| **متصل الآن** | FiveSocket MCP | - | - | سحابي | حساب `demo` قراءة فقط. **السعر مولّد، ما سعر سوق** (قياس 2026-12-22: ارتباط −0.09 مع الذهب الحقيقي)، فلا يُعتمد لا للسعر ولا للتكلفة ولا للـ backtest |

## 3. Skills و plugins لـ Claude Code

| المشروع | ★ | الرخصة | ماذا يضيف | التثبيت |
|---|---|---|---|---|
| Viprasol-Tech/claude-mt5-skills | 0 (جديد) | MIT | linter لأخطاء يقبلها الـ compiler، و Strategy Tester والـ optimization، و retcodes، و VPS | `claude plugin marketplace add Viprasol-Tech/claude-mt5-skills` ثم `claude plugin install mt5-lab@claude-mt5-skills` |
| ThomasPraun/mql-developer | 59 | MIT | مرجع MQL5 كامل: CTrade، المعمارية، إدارة المخاطر، الاختبار | نسخ المجلد إلى `~/.claude/skills/` |
| crxscent/strata-kit | 1 | NOASSERTION | 30 قاعدة اختبار، و skills (ea-build، ea-test، ea-audit)، ومحرك تدقيق تقارير | نسخ `skills/`. الـ MCP الخاص به يحتاج مفتاح من stratatester.com (طرف ثالث) |
| JoelLewis/finance_skills | 303 | MIT | 81 skill مالية عامة | غير ضروري لهذا المشروع |

ملاحظة الجودة: مستودعات الـ skills حديثة وقليلة النجوم. الـ skill نص تعليمات لا كود يُنفَّذ، فالمخاطرة الأمنية منخفضة، لكن يجب قراءته قبل التثبيت.

## 4. مستودعات EA مرجعية للذهب

| المستودع | ★ | الرخصة | الاستخدام |
|---|---|---|---|
| geraked/metatrader5 | 729 | MIT | مرجع بنية EA و Strategy Tester |
| EarnForex/Account-Protector | 129 | Apache-2.0 | حماية الحساب: إغلاق الكل عند حد خسارة |
| BlamzKunG/XAUUSD-Grid-EA | 6 | MIT | grid للذهب: مرجع لآلية السلة |
| peefpee/mt5-martingale-ea | 14 | MIT | مثال martingale بسيط: لفهم الخطر لا لاستخدامه |
| MakajLS/NN-Multi-Position-Manager | 1 | NOASSERTION | إدارة سلة صفقات بنقرة واحدة |

## 5. المعمارية المقترحة

```
[Claude Code + skills (mt5-lab, mql-developer)]
        │
        ├── تطوير واختبار:  mt5-quant (هنا في السحابة عبر Wine)  أو  MCP الرسمي metaeditor (على الـ VPS)
        │        compile → Strategy Tester (every tick, real ticks) → تحليل → تعديل
        │
        ├── بيانات: Dukascopy M1 bid/ask عبر `research/gauntlet` (FiveSocket demo سعرو مولّد)
        │
        └── تشغيل حي: Windows VPS + MT5 + EA  ← المراقبة: MCP الرسمي terminal أو ariadng (demo أولاً)
```

## 6. المطلوب لتشغيل الترجمة والاختبار هنا (بلا لابتوب)
- السماح للبيئة بـ `download.mql5.com` (مصدر MT5 و MetaEditor الرسمي). بدونه لا ترجمة ولا Strategy Tester في السحابة.
- Wine من مستودعات Ubuntu (مسموحة).
- التشغيل الحي 24/5 يبقى على Windows VPS، تُديره من الجوال بتطبيق Remote Desktop.

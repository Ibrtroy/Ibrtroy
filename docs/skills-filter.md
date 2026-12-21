# فلتر الـ Skills والـ Plugins والـ Connectors

التاريخ: 2026-12-20 (آخر تحديث: 2026-12-21) · المرجع: فيديو "Stop installing every Claude skill you see" (59 ثانية، 30 skill في 5 صفوف)

## BLUF

- الحساب فيه **33 plugin = 290 skill و50 agent و73 command و122 MCP server**، إضافة إلى 25 skill حساب و31 connector. المجموع قرابة 337 skill، أي أكثر من ضعف مثال الفيديو (140).
- القرار: **احذف 29 من 33 plugin** و**15 من 25 skill حساب** و**4 connectors متصلة** لا تخدم عملك، ثم أدوات التداول (حُسمت في القسم 4 بتاريخ 2026-12-21). يبقى أقل من 50 skill.
- كلفة قائمة الـ plugin skills تنزل من ~39,500 token إلى ~870 token في كل جلسة [تقدير: عدد الأحرف ÷ 4]، أي انخفاض بنحو 98%.
- الثقة: مرتفعة في القياس (من الملفات مباشرة). متوسطة في قرار الـ connectors الخاصة بالتداول لأنها تعتمد على الوسيط الذي تستخدمه فعلاً (موسومة "قرارك").

## حالة التنفيذ (آخر فحص: 2026-12-21)

| البند | البداية | الآن | المتبقي |
|---|---|---|---|
| Plugins | 33 | 16 (حُذف 18، وأُضيف LMTY Skills) | احذف 12: Agentic Council · Evermuse · LMTY Skills · Desktop Commander · Engineering · Ultronalyser · S&P Global · Transcribe.so · Specway · QuanterLab · Cowork Plugin Management · PPCD Method |
| Skills من الـ plugins | 290 | 195 | الهدف 16 |
| Agents | 50 | 40 | الهدف 0 |
| MCP servers من الـ plugins | 122 | 17 | الهدف 1 |
| كلفة القائمة | ~39,500 token | ~26,900 token (-32%) | الهدف ~870 |
| Skills الحساب | 25 | 20 | احذف 6: algorithmic-art · android-widget-builder · iphone-widget-builder · mcp-builder · artifact-emulator · import-memory (+4 مشروطة) |
| Connectors بلا فائدة | 4 | 0 | تم |
| FiveSocket | 2 | 2، متطابقان الآن: نفس الـ 15 أداة، قراءة فقط | احذف Fivesocket MCP، وأبقِ FiveSocket MT5 |
| TEXT TO QUANT | 1 | 2: ظهرت نسخة ثانية غير مكتملة (4b05b18e) | احذف 4b05b18e |
| أداة backtest | Keel + TEXT TO QUANT | حُسم: المحرك الأساسي Python مجاني داخل repo `trading-lab` | Keel وTEXT TO QUANT اختياريان (القسم 4) |

LMTY Skills (33 skill، ~6,950 token): أدوات ذكاء تنافسي لفرق تسويق المنتجات (battlecards، deal prep، win-loss). الـ server فشل في الاتصال. وحدتا /company و/powermap عندك تغطيان بحث الشركات. احذفه.

QuanterLab: خادمه فشل في الاتصال من السحابة (ERR_PROXY_TUNNEL، 2026-12-21)، فلا يعمل في هذه الجلسات أصلاً. احذفه.

## لماذا هذا مهم: الدليل من هذه الجلسة نفسها

1. كل skill يُقرأ اسمه ووصفه في بداية كل جلسة. مع 290 skill اضطر النظام إلى **قص الأوصاف** (نص تحذير النظام: "This list is shortened to save room"). الوصف المقصوص يعني أن Claude يختار الـ skill الخطأ أو لا يختار شيئاً. هذا بالضبط "slower, dumber" في الفيديو.
2. **47 من 75 MCP server** في الـ plugins فشلت في الاتصال في هذه الجلسة (ERR_PROXY_TUNNEL أو تحتاج تسجيل دخول). تحمّل ولا تعمل.
3. **التكرار**: نفس الوظيفة بثلاث إلى خمس نسخ (القسم 3).
4. 19 plugin أُضيفت يومي 2026-09-24 و25، و7 أخرى في 2026-12-18 خلال ساعة ونصف (من `manifest.json`): دفعات كبيرة، وهذا عكس قاعدة الفيديو "Add one skill at a time".

## قاعدة الفيديو (ما قاله فعلاً)

| الإطار | النص على الشاشة |
|---|---|
| 0:00 | "STOP installing every skill" · 140 installed · context 100% · "thinking, slowly" |
| 0:08 | "sorted by job" · "You only need YOUR row" |
| 0:49 | "All 30 at once?" ثم "installing all 30" (المثال السلبي) |
| 0:51 | "Pick ONE row" · context 18% · "fast again" |
| 0:53 | "Add one skill at a time" · "6 skills, not 140" · "week 1: Superpowers → then the next" |

الخلاصة: الفيديو لا يقول "ثبّت الـ 30". يقول: اختر صفاً واحداً، وأضف واحداً كل مرة.

---

## 1. الـ Plugins (33): أبقِ 4، احذف 29

القياس من `/root/.claude/plugins/synced/*`. الـ tokens = كلفة قائمة الأسماء والأوصاف في كل جلسة [تقدير].

### أبقِ

| Plugin | skills | MCP | tokens | السبب |
|---|---|---|---|---|
| superpowers | 15 | 0 | 695 | الصف الأول في الفيديو و"week 1". التخطيط والاختبار قبل الكود. موجود أصلاً. |
| watch-video | 1 | 0 | 171 | استُخدم في هذه الجلسة لقراءة الفيديو. لا بديل له. |
| exit-memory-update | 0 | 0 | 0 | hook فقط: يعرض تحديث CLAUDE.md عند الخروج. يطابق قاعدتك "اقترح حفظ القرارات". كلفته صفر. |
| playwright | 0 | 1 | 0 | أدوات متصفح deferred (أسماء فقط). مفيد لاختبار الصفحات. |

### احذف

| Plugin | skills · agents · cmds | MCP | tokens | السبب |
|---|---|---|---|---|
| small-business | 44 · 0 · 0 | 35 | 8,911 | رواتب وفواتير وإعلانات لشركة صغيرة. ليس عملك. 35 server كلها فشلت. |
| evermuse | 43 · 0 · 34 | 1 | 7,845 | إدارة منتج. كل skill تقريباً مكرر مرتين داخل نفس الـ plugin. الـ server فشل. |
| agentic-council | 66 · 38 · 9 | 0 | 7,168 | 38 agent تضخّم وصف أداة Agent. يكرر أدواتك /redteam و/devil و/premortem. |
| desktop-commander | 6 · 0 · 0 | 0 | 1,068 | يكرر Bash وRead وEdit المدمجة. (أبقه فقط إن كنت تستخدم Claude Desktop chat للوصول لملفات جهازك.) |
| design-skills | 10 · 0 · 0 | 0 | 1,016 | يكرر agentic-council وanthropic. لا تعمل على UI الآن. |
| data | 10 · 0 · 0 | 8 | 883 | servers لـ Snowflake وDatabricks وBigQuery وAmplitude: لا تستخدمها. التحليل الإحصائي يغطيه Python وxlsx. |
| engineering | 10 · 0 · 0 | 10 | 687 | يكرر superpowers (debug، testing) و/code-review المدمج. |
| ultronalyser | 4 · 2 · 0 | 0 | 646 | تدقيق أمني. /security-review المدمج يكفي. |
| finance | 8 · 0 · 0 | 6 | 585 | محاسبة شركات (SOX، قيود يومية). التداول ليس محاسبة. |
| transcribe-so | 3 · 0 · 1 | 1 | 396 | يكرر watch-video ويحتاج حساباً خارجياً. |
| specway | 4 · 0 · 0 | 1 | 363 | توثيق APIs. لا حاجة. |
| storm | 2 · 3 · 0 | 0 | 332 | يكرر deep-research الموجود في skills الحساب. |
| slatemark | 1 · 0 · 6 | 1 | 294 | بيانات سوق. عندك أدوات تداول أكثر من اللازم أصلاً. الـ server فشل. |
| productivity | 4 · 0 · 0 | 9 | 266 | Asana وJira وLinear وMonday وNotion وSlack: كلها فشلت. |
| cowork-plugin-management | 2 · 0 · 0 | 0 | 173 | إدارة plugins لـ Cowork. لا حاجة. |
| pdf-viewer | 1 · 0 · 4 | 1 | 136 | يكرر skill الـ pdf في الحساب. |
| terros | 1 · 0 · 0 | 1 | 87 | لا علاقة بعملك. |
| lexi-cards | 1 · 0 · 0 | 0 | 73 | بطاقات حفظ مفردات. |
| brightpath-noah | 1 · 0 · 0 | 1 | 55 | تأمين صحي أمريكي. الـ server فشل. |
| ppcd-method | 1 · 0 · 0 | 0 | 45 | طريقة تعلّم. لا حاجة. |
| claude-for-financial-advisors | 8 · 7 · 0 | 37 | 2,567 | أدوات مستشار ثروات أمريكي (Schwab، Orion، Addepar). 37 server كلها فشلت. |
| private-equity | 10 · 0 · 10 | 0 | 1,272 | صناديق ملكية خاصة (IC memo، IRR). ليس عملك. |
| equity-research | 9 · 0 · 9 | 0 | 1,044 | تقارير محللي أسهم مؤسسية. وحدة /company عندك تغطي الحاجة. |
| blackrock-advisor-center-plugin | 7 · 0 · 0 | 1 | 905 | منصة BlackRock للمستشارين. الـ server فشل. |
| human-resources | 9 · 0 · 0 | 5 | 630 | توظيف ورواتب وتقييم موظفين. |
| sp-global | 3 · 0 · 0 | 1 | 430 | يحتاج اشتراك S&P Capital IQ. |
| quanterlab | 4 · 0 · 0 | 1 | 285 | backtest أسهم وwalk-forward. خادمه فشل في الاتصال من السحابة (ERR_PROXY_TUNNEL، 2026-12-21)، ومختبر `trading-lab` يغطي walk-forward مجاناً. |
| equibles | 1 · 0 · 0 | 1 | 243 | بيانات سوق تحتاج حساباً. مصادر البيانات عندك تكفي. |
| ancestralfire | 1 · 0 · 0 | 1 | 177 | أنساب وشجرة العائلة. |

**قبل:** 290 skill · 50 agent · 73 command · 122 MCP server · ~39,500 token
**بعد:** 16 skill · 0 agent · 0 command · 1 MCP server · ~870 token

## 2. Skills الحساب (Anthropic، 25): أبقِ 10، احذف 15

| القرار | Skills |
|---|---|
| أبقِ | docx · pdf · pptx · xlsx · deep-research · doc-coauthoring · docs · skill-creator · google-workspace · web-artifacts-builder |
| احذف | algorithmic-art · android-widget-builder · iphone-widget-builder · brand-guidelines (هوية Anthropic لا هويتك) · canvas-design · slack-gif-creator · theme-factory · internal-comms · morning · import-memory (يُستخدم مرة واحدة) · mcp-builder · artifact-emulator · computer-use · chrome-browser · built-in-browser |

ملاحظة: آخر ثلاثة (computer-use، chrome-browser، built-in-browser) أبقها إن كنت تتحكم في المتصفح من Claude Desktop. في الجلسات السحابية لا تعمل.

## 3. التكرار (لماذا الاختيار يضعف)

| الوظيفة | النسخ المحمّلة الآن |
|---|---|
| تحليل المنافسين | evermuse:competitive-analysis · evermuse:competitor-analysis · evermuse:battlecard · evermuse:competitive-battlecard · agentic-council:competitive-analysis (5) |
| الإغلاق المحاسبي الشهري | finance:close-management · agentic-council:finance-close-checklist · small-business:close-month · small-business:month-end-prep (4) |
| Code review | /code-review المدمج · engineering:code-review · superpowers:requesting-code-review · evermuse:review-pr (4) |
| العصف الذهني | superpowers:brainstorming · evermuse:brainstorm · evermuse:brainstorm-ideas · agentic-council:brainstorm (4) |
| PRD والمواصفات | evermuse:write-prd · evermuse:create-prd · evermuse:spec · evermuse:write-feature-spec (4) |
| التفريغ الصوتي | watch-video · transcribe-so (3 skills) (4) |
| استراتيجية الاختبار | superpowers:test-driven-development · engineering:testing-strategy · agentic-council:testing-strategy (3) |
| قيود اليومية | finance:journal-entry · finance:journal-entry-prep · agentic-council:finance-journal-entries (3) |
| الضرائب | small-business:tax-prep · small-business:tax-season-organizer · agentic-council:finance-tax-research (3) |
| خريطة رحلة المستخدم | design-skills:journey-mapping · agentic-council:journey-mapping · evermuse:customer-journey-map (3) |
| Debugging | superpowers:systematic-debugging · engineering:debug (2) |
| الرواتب | small-business:payroll-prep · small-business:plan-payroll (2) |

## 4. الـ Connectors (32): الأولوية للـ 4 المتصلة، ثم أدوات التداول

العدد 32 = الـ 31 الأصلية + نسخة ثانية من TEXT TO QUANT (4b05b18e) ظهرت في 2026-12-21.

### غير متصلة أصلاً (15): تنظيف فقط، لا تؤثر على الأداء

#memory · Alpha Vantage · Blackthorn Forge (فعاليات Salesforce) · Clio (قانون) · ElevenLabs · Notion · Quantconnect · Revolut X · Slack · TestChimp · TEXT TO QUANT 4b05b18e (نسخة مكررة) · Tradingmcp (يحتاج إعادة اتصال) · TradingView · Upwork · Webull

تصحيح: هذه لا تُحمَّل في الجلسة (`enabledInChat: false`)، فكلفتها على الـ context صفر. حذفها ترتيب للقائمة فقط، فلا أولوية له.

### متصلة ولا تخدم عملك (4): احذف (تم: الأربعة disconnected في 2026-12-21)

| Connector | السبب |
|---|---|
| MCPJam | اختبار MCP servers. قرابة 165 أداة deferred. أكبر حمل بلا فائدة. |
| Windsor.ai | تقارير إعلانات ووسائل تواصل (Meta Ads، Google Ads). |
| PlaceCall | مكالمات لشركات أمريكية. |
| Perplexity Computer | نقل dashboards إلى Perplexity. |

### التداول: القرار بعد خطة trading-lab (2026-12-21)

الخطة: مختبر Python مجاني في repo خاص اسمه `trading-lab` (بيانات Dukascopy وBinance وYahoo المجانية، وbacktest بتكاليف حقيقية). لذلك لا يلزم connector جديد، ويكفي connector واحد للوسيط.

| Connector | الحالة | الوظيفة | القرار |
|---|---|---|---|
| FiveSocket MT5 | متصل | MT5 قراءة فقط: الحساب، الصفقات، شموع M1 إلى D1، مواصفات الرمز، backtest لقواعد بسيطة (15 أداة) | **أبقِ**: للربط والمراقبة فقط. الحساب المتصل الآن (FiveSocket-Demo) أسعاره محاكاة، فلا يصلح مصدراً للبيانات أو التكاليف |
| Fivesocket MCP | متصل | نفس الـ 15 أداة حرفياً بعد إعادة ربطه | **احذف**: نسخة مكررة |
| Keel | متصل | backtest وpaper على Hyperliquid: crypto وأسهم ومؤشرات وسلع وFX | اختياري: محرك مستقل ثانٍ للمقارنة |
| TEXT TO QUANT | متصل | backtest بلغة طبيعية، 182 أداة بينها أوامر تنفيذ. خطتك تغطي crypto فقط (Binance spot) | اختياري: للكريبتو فقط |
| TEXT TO QUANT 4b05b18e | غير مكتمل | نسخة ثانية من نفس الخدمة | **احذف** |
| Coinversa Pulse | متصل | تحليلات Hyperliquid: خرائط التصفية والحيتان | اختياري: أقرب بيانات حقيقية لمفهوم "السيولة" في SMC، للكريبتو فقط |
| Gemini | متصل | بورصة crypto (قراءة) | غير لازم: أرشيف Binance المجاني أعمق |
| TradingView | غير مكتمل | الـ MCP الرسمي يحتاج خطة Essential أو أعلى | غير لازم مع الخطة المجانية |
| Tradingmcp | يحتاج إعادة ربط | بلا وصف ولا مصدر معروف | لا تعِد ربطه قبل فحص مصدره |
| Quantconnect | غير مكتمل | محرك backtest ثالث | لاحقاً عند الحاجة |

### أبقِ

Gmail · Google Drive · Google Docs · Google Sheets · Google Calendar · Google Slides · YouTube Transcript (مصدر T3 لبحثك) · FiveSocket MT5، والاختياريات أعلاه إن استخدمتها.

---

## 5. كيف تحذف (لا أستطيع الحذف من هنا)

هذه العناصر تأتي من حسابك على claude.ai وتُنسخ إلى كل جلسة عند بدايتها. حذف الملفات داخل هذه الحاوية مؤقت، وتعود في الجلسة التالية. لذلك الحذف من الإعدادات:

1. **Connectors:** https://claude.ai/customize/connectors ← افتح كل connector في قائمة الحذف ← Disconnect أو Remove. المتبقي الآن: Fivesocket MCP وTEXT TO QUANT 4b05b18e.
2. **Skills الحساب:** claude.ai ← Customize ← Skills ← أطفئ كل skill في قائمة الحذف (القسم 2).
3. **Plugins:** claude.ai ← Customize ← Plugins ← أزل الـ 12 المتبقية (جدول حالة التنفيذ).
   - `ListPlugins` أعاد قائمة فارغة لحسابك الشخصي، والـ manifest يذكر 16 plugin كلها من `anthropic-plugin-directory` (2026-12-21). فإن لم تجد زر الإزالة في Customize فهي مفعّلة على مستوى المنظمة: افتحها من إعدادات المنظمة (Admin) إن كنت المالك.
4. افتح جلسة جديدة بعد الحذف. القائمة تُبنى عند بداية الجلسة، والجلسة الحالية لن تتغير.

**فحص النجاح:** في الجلسة الجديدة اطلب "كم skill محمّل؟". الهدف أقل من 50، ولا يظهر تحذير قص الأوصاف.

## 6. بعد الفلتر: التثبيت (مؤجل حسب طلبك)

من الـ 30 في الفيديو:

- **موجود ويبقى (2):** Superpowers · Anthropic Skills.
- **مغطّى في تفضيلاتك مجاناً (5)، لا تثبّته:** I Have ADHD (= BLUF، "ابدأ بالنتيجة") · Humanizer (= قائمة الكلمات الممنوعة) · Karpathy Skills و Ponytail (= "ponytail: أقصر طريق"، "أبسط حل"، "السبب الجذري") · Caveman (= "لا تمهيد ولا تكرار").
- **المرشحون لصفك (تفكيك وبحث)، واحد كل أسبوع:**
  1. Last 30 Days (`mvanhorn/last30days-skill`): بحث حي في Reddit وX وYouTube خلال آخر 30 يوماً = مصادر T3 عندك. تحذير: في الجلسات السحابية هذه المواقع محجوبة بالـ proxy، فيعمل على جهازك فقط.
  2. Rea (`morluto/rea`) أو نسخته الخفيفة LeanRea (`aicodeking/leanrea`، 8 KB بلا MCP): تفكيك أي تطبيق = /teardown و/product.
  3. Archify (`tt-a1i/archify`): يحوّل أي فكرة أو خطة إلى diagram = خريطة mermaid في قالبك.
- **الباقي (21):** ليس صفك الآن. أبرز الأسباب: ECC وgstack وBMAD حزم ضخمة (عكس فكرة الفيديو)، Career Ops للبحث عن وظيفة، صف التصميم والفيديو لعمل UI وإنتاج فيديو لا تقوم به حالياً.

## 7. المصادر

| المصدر | النوع | التقييم | التاريخ |
|---|---|---|---|
| ملفات `/root/.claude/plugins/synced/*` و`manifest.json` في هذه الجلسة | T1 قياس مباشر | A1 | 2026-12-20 |
| `ListConnectors` و`ListPlugins` (claude.ai) | T1 | A1 | 2026-12-20 |
| رسائل فشل الاتصال للـ MCP servers في هذه الجلسة | T1 | A1 | 2026-12-20 |
| `ListConnectors`، وقائمة أدوات الجلسة، و`manifest.json`، ورسائل فشل الاتصال (إعادة الفحص) | T1 | A1 | 2026-12-21 |
| الفيديو: 30 إطاراً كل ~2 ثانية، قراءة النص على الشاشة | T3 | B2 | رُفع 2026-12-20 |
| GitHub Search API: مستودعات الـ 30 skill (النجوم وتاريخ آخر push) | T1 للوجود، T3 للجودة | B2 | 2026-12-20 |

فجوات: لم يُفرَّغ صوت الفيديو (huggingface.co محجوب، فتعذّر تنزيل نموذج Whisper). المحتوى مأخوذ من النص على الشاشة فقط، وهو يغطي أسماء الـ 30 والرسالة الختامية.

# البحث: ماذا تقول الأدلة عن نمط SMC اليومي (قُرئت المصادر في 2026-12-30)

## الخلاصة في خمسة أسطر
1. الأساس الميكانيكي موجود جزئيا: stop-loss clustering و price cascades مثبتة في FX [1][2]، لكن حجمها المقاس صغير ولا يثبت أن نمط SMC يربح.
2. كل اختبار مفتوح وجدته لـ FVG و OB و sweep بقواعد ثابتة وتكاليف لم يتفوق بوضوح على random أو placebo [12] إلى [18]. لم أجد ورقة محكمة تختبرها.
3. يدعم تصميمنا: ticks حقيقية، random baseline، القرار عند close، sealed data، Deflated Sharpe، وقاعدة "الوقف قبل الهدف في نفس الدقيقة".
4. يعارض: توقع أن 5m يتحمل التكلفة، وأن الوقف الضيق أفضل، وأن تكديس الشروط (confluence) يصنع edge.
5. تستحق اختبارا مسجلا مسبقا: سقف لنسبة spread إلى حجم الوقف، نافذة London/New York، استبعاد الأخبار الكبرى، volatility regime. كل إضافة ترفع عدد trials.

ملاحظة: SPEC v1.2 على الذهب فقط، وأغلب الأدلة الأكاديمية على FX. نقلها إلى الذهب استنتاج لا دليل.

## 1. آلية السوق
**مع:**
- Osler: أوامر stop-loss تتكدس خلف الأرقام المدورة مباشرة. في أوامر الشراء، 14.4% عند النهايات 01 إلى 10 مقابل 7.4% عند 90 إلى 99 [1].
- بعد اختراق الرقم المدور تكون الحركة أسرع من المعتاد: الفرق خلال 15 دقيقة 0.77 إلى 1.30 جزء من مئة بالمئة (تقريبا basis points) على ثلاثة أزواج، 1996 إلى 1998، ويدوم ساعات لا أياما [2].
- مستويات support/resistance المنشورة من ستة بيوت ارتد عنها السعر 60.8% مقابل 56.2% لمستويات عشوائية [3].
- order flow يفسر أكثر من 50% (R²) من تغير السعر اليومي [8]. لكنه تفسير متزامن لا تنبؤ، ولا نملك بيانات order flow.

**ضد، أو لا ينجو من التكلفة:**
- Neely و Weller: قواعد تقنية كل نصف ساعة تتنبأ قبل التكلفة، ومع تكلفة واقعية لا excess return. أعلى break-even لقواعد التدريب بلا تكلفة 1.01 bp للجهة الواحدة [4].
- Krohn وآخرون: الدولار يرتفع قبل fixes طوكيو وأوروبا ثم ينعكس (نحو 2 bp)، وبعد spread يخسر آخذ السيولة بشكل معنوي [5].
- ستة عشر أثرا زمنيا (منها intraday momentum و London fix) على CFD، 2020 إلى 2026: لم ينج منها أي واحد [13].
- false breakouts: لم أجد دراسة محكمة بأرقام معتمدة. أقرب اختبار: 3,485 اختراقا لقمة/قاع الأمس في S&P و Nasdaq، قبل التكلفة sweep reversal و breakout كلاهما مثل العملة [17].

## 2. اختبارات مباشرة لأفكار SMC/ICT
| الاختبار | العينة والتكلفة | النتيجة |
|---|---|---|
| خمسة مداخل SMC على M5 و M15 منها XAUUSD [12] | out-of-sample بعد spread، random بنفس stop/target | تفوق على random في 21 من 50 خلية، ولا واحدة معنوية، أعلى t = 1.04. ذهب M15: من -0.05R إلى +0.06R، و random +0.004R |
| FVG M15: EURUSD, GBPUSD, XAUUSD [15][20] | 6,219 صفقة ثم 6,760 مقفلة، spread وعمولة | PF 0.84 ثم 0.91. random 0.85. بلا تكلفة 1.00 |
| OB بثلاثة تعريفات، نفس الأزواج [16][20] | M15 ثم H1 مقفل 1,162 صفقة | PF 0.79 ثم 0.95، و random 0.95. الأشد تقييدا لم يصلح شيئا. الذهب على H1 بلغ 1.12 وكل الربح من 2024 |
| ForexTester: 264,541 فجوة [14] | خمس أدوات، 5m و1h و4h، matched control | 94.9% تُملأ لكن مستوى تحكم يُلمس أكثر. full stack أسوأ من الفجوة وحدها (32.1% مقابل 33.7% على 5m عند 1:2) |
| XAUUSD H1، 2022 إلى 2025 [11] | real spread و slippage و swap | 1,928 صفقة خسرت 1,151$. النسخة المقيدة: 123 صفقة، PF 0.99 |
| FVG مع placebo zones [18] | ثلاثة أسواق 30m، بلا تكلفة | الفرق المجمع -0.04 نقطة مئوية (95%: -1.2 إلى +1.1) |

التناقض الوحيد: ForexTester وجد خلية رابحة واحدة (H4 عكس الاتجاه الأسبوعي، 192 صفقة) ووصفها أصحابها بأنها غالبا صدفة [14]. ووجد تماثلا صغيرا بعد تكوّن الفجوة بساعة إلى أربع (نحو نقطة واحدة، تساوي spread). كل هذه المصادر T3 ذاتية النشر، وقيمتها في القواعد المعلنة والـ control لا في سمعة أصحابها.

## 3. نسب الربحية الأساسية
- البرازيل، عقود الأسهم الآجلة: من بدأ 2013 إلى 2015 واستمر 300 يوم على الأقل، 97% خسروا، و0.4% فقط كسبوا أكثر من موظف بنك (54$ يوميا) [21].
- تايوان 1992 إلى 2006: أقل من 1% من day traders يحققون ربحا موثوقا ومتوقعا بعد الرسوم. أفضل 500 حققوا في السنة التالية 37.9 bp يوميا بعد الرسوم [22].
- ESMA (27-03-2018): 74% إلى 89% من حسابات CFD للأفراد تخسر، ومتوسط الخسارة 1,600€ إلى 29,000€ [23].
- FCA (06-12-2016): 82% من العملاء خسروا [24].

هذه أسواق وأدوات مختلفة، وهي base rates لا حكم على نمطنا.

## 4. ممارسات المختبر
| الأداة | تحمي من | المصدر |
|---|---|---|
| Walk-forward | اختيار parameters بمعرفة المستقبل | Pardo (كتاب لم أفتحه) |
| Purged و combinatorial CV | تسرب labels المتداخلة، والاعتماد على مسار واحد | López de Prado 2018 [29]، قرأت الملخص وصفحة ثانوية فقط |
| Deflated Sharpe | تضخم Sharpe بسبب كثرة المحاولات وعدم الطبيعية | [25] |
| PBO / CSCV | اختيار نسخة تفشل خارج العينة | [26] |
| White Reality Check | أن يكون أفضل نموذج صدفة data snooping | [27] |
| Hansen SPA | نفس الهدف، أقوى وأقل تأثرا بالنماذج السيئة | [28]، فتحت صفحة التوثيق فقط؛ التطبيق في arch [37] |
| Random-entry و placebo | نسب drift أو شكل stop/target إلى النمط | لا مصدر أولي واحد؛ أمثلة [12][14][18] |
| نمذجة التكلفة | spread لحظة التشغيل لا يمثل وقت الاتجاه: في مؤشر synthetic كان المتوسط 9 أضعاف | [12] |
| قواعد fill داخل الشمعة | افتراض ترتيب high/low. TradingView و Nautilus يستعملان heuristic | [30][31] |

## 5. الأدوات مفتوحة المصدر
| الأداة | الرخصة وآخر إصدار | ما تعطي | الفخ |
|---|---|---|---|
| NautilusTrader [31][32] | LGPL-3.0+، 1.231.0 (2026-08-02) | محرك event-driven ونفس المكونات للـ live | الافتراضي Open, High, Low, Close دائما؛ فعّل bar_adaptive_high_low_ordering أو استعمل ticks |
| vectorbt [33] | Apache 2.0 + Commons Clause، 1.2.2 (2026-11-28) | مسح شبكات ضخمة و random signals | ليست OSI بالكامل؛ limit orders في PRO |
| backtesting.py [34] | AGPL-3.0، 0.6.6 (2026-07-22) | بسيط وسريع | spread ثابت نسبي، لا يقبل spread من ticks |
| PineTS [35] | AGPL-3.0، npm 0.13.2 (2026-12-23) | تشغيل Pine v6 في Node لمقارنة المؤشر بالمحرك | دعم Pine الأصلي "experimental" |
| PyneCore [36] | Apache 2.0 | Pine style في Python مع مقارنة معلنة بـ TradingView | تحويل ملف .pine يتطلب خدمة خارجية بمفتاح API |
| smartmoneyconcepts [38][39] | MIT، 0.0.27 (2026-04-03) | تعريفات جاهزة للمقارنة | **look-ahead** في fvg و swing_highs_lows |
| arch [37] | NCSA، 9.0.0 (2026-11-11) | SPA و Reality Check | لا |

تفاصيل smartmoneyconcepts: الكود الحالي يستعمل shift(-1) و shift سالبا للـ swings. في issue #101 (2026-04-01) قال مستخدم إن PF على XAUUSD M15 هبط من 7.32 إلى 1.82 بعد إزالة التسرب (ادعاء لم أتحقق منه). إصلاح causal=True في PR #95 غير موجود في master. issue #93: order block يظهر ثم يختفي مع وصول شموع جديدة. issue #46: مشكلة DST في sessions. الخلاصة: لا نستعملها في الاختبار.

## 6. ما ينقص مواد SMC
- **تعريف:** حجم الفجوة، نقطة الدخول، مدة الانتظار كلها متروكة للعين [15]. للـ order block ثلاثة تعريفات شائعة على الأقل [16].
- **وقت المعرفة:** OB يُرسم على شمعة سابقة قبل أن يمكن معرفته، والمناطق الفاشلة تُحذف من الرسم [18].
- **إبطال وانتهاء:** يجب تحديد متى تموت المنطقة.
- **التكرار:** نحو 17 فجوة يوميا لكل سوق على M15 قبل فلتر الحجم [15].
- **التكاليف:** على M5 forex عند وسيط واحد كان spread يساوي 28% إلى 34% من ATR [12]. الوقف الضيق دفع نحو 0.25R لكل صفقة sweep [17].
- **الأخبار وحجم المركز:** غير محددين في دروسنا أيضا (evidence.md).

**فيديوهات تختبر ببيانات** (قنوات صغيرة جدا، وليست "مرموقة"؛ لم أجد قناة شهيرة تقدم إحصاء):
1. [FVG، 5.5 سنوات](https://www.youtube.com/watch?v=RRSNXHJXWaI): لا يتفوق على random؛ الكود منشور [20].
2. [Order block](https://www.youtube.com/watch?v=cIgnzEvLaXA): coin flip على H1.
3. [Liquidity sweeps، 3,485 اختراقا](https://www.youtube.com/watch?v=N8olgHza88Q): sweep يخسر 0.25R بعد التكلفة، PF 0.69. أسهم لا FX.

فيديو شائع بعنوان "Tested 1001+ Times" (93K مشاهدة) لا يعرض في نصه أي إحصاء [19].

## 7. ما الذي يجعل السعر يكمل
- **Volatility و news:** في S&P ETF (1993 إلى 2013) عائد أول نصف ساعة يتنبأ بآخر نصف ساعة: R² 1.6%، ومع نصف الساعة قبل الأخيرة 2.6%، ويبلغ 3.3% عند تقلب مرتفع، وأقوى في أيام أخبار كبرى [6]. ليس FX ولا ذهبا، وبلا تكاليف CFD.
- **Trend persistence:** أكثر من 60 عقدا آجلا منها العملات والسلع: Sharpe إجمالي 0.87 إلى 1.73 لآخر 30 دقيقة قبل الإغلاق، ثم ينعكس خلال أيام [7]. FX spot بلا إغلاق واضح. في روبل/دولار يعتمد الأثر على ساعات التداول وأقوى في الأزمات [9].
- **الأخبار:** مفاجآت الإعلانات تسبب jumps، والخبر السيئ أثره أكبر [10]؛ NFP وقرار الفيدرالي الأهم عبر الأصول [40]. هذا سبب لاستبعادها أو دراستها منفصلة، لا دليل على استمرار بعدها.
- **وقت اليوم:** في [15][16] كانت New York الأفضل (0.94 و 0.91) وبعد 17:00 UTC الأسوأ، وكلها تحت 1.
- **HTF trend:** ساعد قليلا في [11] (من -192$ إلى -12$)، ولم يصنع edge. في [14] الخلية الوحيدة الرابحة كانت عكس الاتجاه.

## اقتراحات pre-registration (استنتاجي، لا نتيجة مثبتة)
1. رفض الصفقة إذا تجاوز spread نسبة محددة من مسافة الوقف (مثلا 10%).
2. London و New York فقط (موجود جزئيا في P15 و P16).
3. حظر 30 دقيقة حول NFP و CPI و FOMC.
4. ATR percentile مرتفع مقابل منخفض.
5. sweep لمستوى قرب رقم دولاري مدور (امتداد من FX لم يختبر على الذهب).
6. time stop خلال ساعات [2].
7. إضافة control من نوع placebo zone إلى جانب random entries.

## جدول المصادر
| # | المصدر | التاريخ | Tier | Admiralty |
|---|---|---|---|---|
| 1 | [Osler, Currency Orders, SR125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf) | 2001-03 | T1 | A2 |
| 2 | [Osler, Price Cascades, SR150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf) | 2002-06 | T1 | A2 |
| 3 | [Osler, Support for Resistance](https://resources.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf) | 2000-07 | T1 | A2 |
| 4 | [Neely & Weller](https://fraser.stlouisfed.org//docs/publications/frbsl_wp/1999-016.pdf) | 2001-01 | T1 | B2 |
| 5 | [Krohn, Mueller, Whelan](https://www.wu.ac.at/fileadmin/wu/d/ri/isk/VSFX_2022/Paper/Session_III_1a_Krohn__foreign_Exchange_Fixings_Returns_Around_The_Clock_0712.pdf) | 2022-07 | T3 | B2 |
| 6 | [Gao et al., نسخة أولية لورقة JFE](https://c.mql5.com/forextsd/forum/173/intraday_momentum_-_the_first_half-hour_return_predicts_the_last_half-hour_return.pdf) | 2018 (JFE) | T1 | B2 |
| 7 | [Baltussen et al., JFE](https://www3.nd.edu/~zda/intramom.pdf) | 2021 | T1 | A2 |
| 8 | [Evans & Lyons, الملخص](https://www.nber.org/papers/w7317) | 1999 | T1 | A2 |
| 9 | [Elaut et al., الملخص](https://econpapers.repec.org/article/eeefinmar/v_3a37_3ay_3a2018_3ai_3ac_3ap_3a35-51.htm) | 2018 | T1 | A2 |
| 10 | [Andersen et al., الملخص](https://www.nber.org/papers/w8959) | 2002 | T1 | A2 |
| 11 | [MQL5: SMC على الذهب](https://www.mql5.com/en/blogs/post/785104) | 2026-12-16 | T3 | C3 |
| 12 | [MQL5: 49,000 backtest](https://www.mql5.com/en/blogs/post/779464) | 2026-11-06 | T3 | C3 |
| 13 | [MQL5: 16 أثرا](https://www.mql5.com/en/blogs/post/785045) | 2026-12-21 | T3 | C3 |
| 14 | [ForexTester FVG (شركة تبيع أداة)](https://forextester.com/blog/fair-value-gap-backtest/) | 2026-11-24 | T3 | C3 |
| 15 | [Trading Bots Tested: FVG](https://www.youtube.com/watch?v=RRSNXHJXWaI) | 2026-12 | T3 | C3 |
| 16 | [Trading Bots Tested: OB](https://www.youtube.com/watch?v=cIgnzEvLaXA) | 2026-12 | T3 | C3 |
| 17 | [QuantFlow: sweeps](https://www.youtube.com/watch?v=N8olgHza88Q) | 2026-12 | T4 | D3 |
| 18 | [TradingView: FVG placebo](https://www.tradingview.com/script/Kbq3WncE-Fair-Value-Gap-FVG-Statistics-with-Placebo-Control/) | 2026-08-12 | T3 | C3 |
| 19 | [Trade with Pat](https://www.youtube.com/watch?v=yFPrP6nJRYQ) | 2026 | T4 | E5 |
| 20 | [the-ea-lab: الكود وسجل الصفقات](https://github.com/nguyenhuuduchn/the-ea-lab) | 2026-12 | T3 | C2 |
| 21 | [Chague et al., الملخص](https://econpapers.repec.org/RePEc:spa:wpaper:2019wpecon47) | 2019-12 | T3 | B2 |
| 22 | [Barber et al., JFM, الملخص](https://econpapers.repec.org/RePEc:eee:finmar:v:18:y:2014:i:c:p:1-24) | 2014 | T1 | A2 |
| 23 | [ESMA](https://www.esma.europa.eu/press-news/esma-news/esma-agrees-prohibit-binary-options-and-restrict-cfds-protect-retail-investors) | 2018-03-27 | T1 | A1 |
| 24 | [FCA](https://www.fca.org.uk/news/press-releases/fca-proposes-stricter-rules-contract-difference-products) | 2016-12-06 | T1 | A1 |
| 25 | [Deflated Sharpe، الملخص](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551) | 2014 | T1 | A2 |
| 26 | [PBO، الملخص](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2326253) | 2015 | T1 | A2 |
| 27 | [White, Reality Check، الملخص](https://www.econometricsociety.org/publications/econometrica/2000/09/01/reality-check-data-snooping) | 2000 | T1 | A1 |
| 28 | [Hansen SPA، صفحة التوثيق](https://ideas.repec.org/a/bes/jnlbes/v23y2005p365-380.html) | 2005 | T1 | A3 |
| 29 | [AFML ch.1](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3104847) و [Wikipedia: Purged CV](https://en.wikipedia.org/wiki/Purged_cross-validation) | 2018 | T3 | C3 |
| 30 | [Pine: Strategies](https://www.tradingview.com/pine-script-docs/concepts/strategies/) و [Repainting](https://www.tradingview.com/pine-script-docs/concepts/repainting/) | 2026 | T1 | A1 |
| 31 | [Nautilus: bar execution](https://nautilustrader.io/docs/latest/concepts/backtesting/bar-execution/) | 2026 | T1 | A1 |
| 32 | [PyPI: nautilus-trader](https://pypi.org/pypi/nautilus-trader/json) | 2026-08-02 | T1 | A1 |
| 33 | [PyPI: vectorbt](https://pypi.org/project/vectorbt/) | 2026-11-28 | T1 | A1 |
| 34 | [PyPI: backtesting](https://pypi.org/pypi/backtesting/json) و [التوثيق](https://kernc.github.io/backtesting.py/doc/backtesting/backtesting.html) | 2026-07-22 | T1 | A1 |
| 35 | [PineTS](https://github.com/QuantForgeOrg/PineTS) و [npm](https://registry.npmjs.org/pinets) | 2026-12-23 | T1 | A2 |
| 36 | [PyneCore](https://github.com/PyneSys/pynecore) | 2026-12-29 | T3 | B3 |
| 37 | [PyPI: arch](https://pypi.org/pypi/arch/json) و [توثيق multiple comparisons](https://arch.readthedocs.io/en/latest/multiple-comparison/multiple-comparisons.html) | 2026-11-11 | T1 | A2 |
| 38 | [smc.py](https://raw.githubusercontent.com/joshyattridge/smart-money-concepts/master/smartmoneyconcepts/smc.py) و [PyPI](https://pypi.org/project/smartmoneyconcepts/) | 2026-04-03 | T1 | A1 |
| 39 | Issues [101](https://github.com/joshyattridge/smart-money-concepts/issues/101)، [93](https://github.com/joshyattridge/smart-money-concepts/issues/93)، [46](https://github.com/joshyattridge/smart-money-concepts/issues/46) و [PR 95](https://github.com/joshyattridge/smart-money-concepts/pull/95) | 2024 إلى 2026 | T3 | C3 |
| 40 | [Lahaye, Laurent, Neely](https://fraser.stlouisfed.org//docs/publications/frbsl_wp/2007-032.pdf) | 2009 | T1 | A2 |

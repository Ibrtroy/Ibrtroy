# SMC Backtest: مجاني على بيانات السوق الحقيقية

اختبار Smart Money Concepts (نموذج ICT الأصلي) على فوركس وذهب وكريبتو، ببيانات ومكتبات مجانية بالكامل، وبلا أي حساب أو مفتاح API.

| المكوّن | المصدر | التكلفة |
|---|---|---|
| بيانات الفوركس والذهب (EURUSD, GBPUSD, USDJPY, XAUUSD) | Dukascopy عبر [dukascopy-node](https://github.com/Leo4815162342/dukascopy-node) | مجاني |
| بيانات الكريبتو (BTC, ETH, SOL, BNB) | أرشيف Binance العام + `data-api.binance.vision` للحظي | مجاني |
| محرك الباك تيست | `smc.py` (محاكاة محافظة) + [backtesting.py](https://github.com/kernc/backtesting.py) للتحقق المستقل | مجاني |

## التشغيل
```bash
cd backtest
./setup.sh                       # تثبيت + تحميل 4 سنوات بيانات (~17 دقيقة أول مرة)
python run_backtest.py           # باك تيست فريم 15 دقيقة -> reports/REPORT.md
python run_backtest.py --tf 1h   # نفس الاستراتيجية على فريم الساعة -> reports/REPORT_1h.md
python fetch_data.py --live      # جلب آخر الشموع المغلقة
python scan.py                   # أقرب سوق لمنطقة دخول -> reports/SCAN.md + reports/charts/
python crosscheck.py EURUSD      # مقارنة النتائج مع backtesting.py
python robustness.py --tf 1h     # Monte Carlo + Walk-forward + Sensitivity -> reports/ROBUSTNESS_1h.md
python -m pytest -q              # اختبارات: لا look-ahead، الوقف أولاً، التكاليف
```

## الملفات
- `RULES.md`: قواعد SMC ووقف الخسارة كما بُرمجت، ومعيار الحكم، والمصادر.
- `smc.py`: الكاشف (Swings, BOS/MSS, Sweep, FVG, Discount, Kill Zones) والمحاكي.
- `run_backtest.py`: الإعداد الأساسي + 48 إعداداً للحساسية + مقارنة بالدخول العشوائي.
- `scan.py`: مسح لحظي، دعم ومقاومة من فريم الساعة، ورسم الخطوط والمناطق.
- `reports/`: التقارير والصفقات والرسوم.

## النتيجة (بيانات 2023-01 حتى 2026-12)
- **فريم 15 دقيقة: مرفوض بدليل.** صفر من 96 إعداداً ربح بعد التكاليف، لا داخل العينة ولا خارجها. الإشارة قبل التكاليف قريبة من الدخول العشوائي، والتكاليف تأكل 0.1R في الفوركس و0.25R في الكريبتو لكل صفقة.
- **فريم الساعة: غير مثبت.** أفضل من 15 دقيقة لأن التكلفة أصغر نسبة للوقف. عنقود واحد (فوركس + اتجاه 4 ساعات + Kill Zones) إيجابي في الفترتين، لكن بـ 18 إلى 27 صفقة فقط خارج العينة. يحتاج forward test قبل أي مال حقيقي.

### اختبارات المتانة الثلاثة (`robustness.py`)
| الاختبار | 15m فوركس | 15m كريبتو | 1h كريبتو | 1h فوركس |
|---|---|---|---|---|
| Walk-forward (خارج العينة) | −0.21R (317) | −0.31R (655) | −0.24R (104) | **+0.12R (43)** |
| Monte Carlo: احتمال edge > 0 | 0% | 0% | 5% | 73% |
| إعدادات رابحة (حساسية) | 0/48 | 0/48 | 5/48 | 10/48 |

الوحيد الباقي: فوركس 1h + اتجاه 4h + Kill Zones + RR 1.5. غير مثبت إحصائياً (يحتاج نحو 300 صفقة، أي أزواج أكثر أو forward test).

هذا تحليل بيانات تاريخية، لا توصية تداول.

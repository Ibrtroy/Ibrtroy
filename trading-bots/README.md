# 5 مستودعات تداول مجانية: مثبتة ومشغّلة

المصدر: فيديو "Stop paying monthly for a trading bot" (35 ثانية). كل مستودع مثبّت هنا، ومعه backtest حقيقي اشتغل فعلاً، والمخرجات الكاملة في `results/`.

| # | المستودع | اللغة · الرخصة | النجوم (حسب الفيديو) | ماذا يفعل |
|---|---|---|---|---|
| 01 | [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | Python · GPL-3.0 | 55.7K | بوت كريبتو كامل: backtest، hyperopt، dry-run، live، Telegram/WebUI |
| 02 | [kernc/backtesting.py](https://github.com/kernc/backtesting.py) | Python · AGPL-3.0 | 9.1K | اختبار فكرة استراتيجية بأسطر قليلة |
| 03 | [polakowo/vectorbt](https://github.com/polakowo/vectorbt) | Python · Apache-2.0 + Commons Clause | 9.5K | اختبار آلاف التركيبات دفعة واحدة (vectorized) |
| 04 | [QuantConnect/Lean](https://github.com/QuantConnect/Lean) | C# + Python · Apache-2.0 | 22.1K | محرك QuantConnect: أسهم، futures، options، من backtest إلى live |
| 05 | [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader) | Rust + Python · LGPL-3.0 | 30.6K | محرك تداول event-driven بمستوى production |

## النتائج (تشغيل 2026-12-18)

| # | الاختبار | البيانات | النتيجة |
|---|---|---|---|
| 01 | `SampleStrategy` (RSI + TEMA + Bollinger) على BTC/USDT و XRP/USDT | Binance 5m، 2025-11-24 إلى 2025-12-04 | 15 صفقة، +4.1%، drawdown 2.48% |
| 02 | SMA 10/20 crossover، عمولة 0.2% | GOOG يومي 2004-2013 (مرفق مع المكتبة) | +455.7% مقابل buy & hold +607.4%، 94 صفقة |
| 03 | 190 تركيبة MA fast/slow، رسوم 0.1% + slippage 0.05% | BTC/USDT 5m (نفس بيانات 01) | 23.7% فقط من التركيبات ربحت، الوسيط -3.79%، buy & hold +6.34% |
| 04 | EMA 20/50 long-only على SPY | SPY يومي 2010-2020 (مرفق مع Lean) | +145% صافي، CAGR 8.48%، drawdown 17.5%، Sharpe 0.53 |
| 05 | `EMACross` 20/60 long/short (margin 1x) | BTC/USDT 5m (نفس بيانات 01) | 53 صفقة، 10,000 إلى 9,683 USDT (-3.2%) |

### القراءة الصحيحة لهذه الأرقام: [غير مثبت]
- كل النتائج in-sample. لا holdout، ولا walk-forward، ولا اختبار بعد التكاليف الكاملة.
- 01 و 03 و 05 على 10 أيام فقط من 5m. هذه عينة صغيرة لا تثبت شيئاً.
- 02 و 04: الاستراتيجيتان خسرتا أمام buy & hold. هذا هو تحذير الفيديو نفسه: **backtest ≠ profit**.
- 03 يوضح فخ الـ overfitting: لو اخترت "أفضل" تركيبة من 190 فأنت اخترت الضجيج غالباً.
- القاعدة: paper trade أولاً (Freqtrade `dry_run: true` مفعّل في `config.json`).

## التشغيل على جهازك

```bash
cd trading-bots
bash setup.sh        # يثبّت الأربعة من PyPI، ويبني Lean من المصدر لو كان .NET 10 مثبتاً
```

أو كل واحد منفرداً:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd 01-freqtrade && ../.venv/bin/freqtrade backtesting -c config.json --userdir user_data --strategy SampleStrategy --timerange 20251124-20251205
cd 02-backtesting-py && ../.venv/bin/python sma_cross.py      # يكتب sma_cross.html (رسم تفاعلي)
cd 03-vectorbt && ../.venv/bin/python sweep.py
cd 05-nautilus-trader && ../.venv/bin/python ema_cross_btc.py
```

### بيانات أحدث لـ Freqtrade
```bash
freqtrade download-data -c config.json --userdir user_data --timerange 20250101- -t 5m 1h
```

### ملاحظات تقنية
- **Freqtrade `run_offline.py`**: بيئة التشغيل السحابية تحجب `api.binance.com`، وFreqtrade يحمّل قائمة الأسواق عند البدء حتى في الـ backtest. الملف يحقن قائمة أسواق ثابتة لـ BTC/XRP/ETH-USDT. على جهازك لا تحتاجه.
- **Lean**: لا يوجد Docker daemon في البيئة السحابية، فبُني من المصدر بـ .NET 10 SDK. البديل الرسمي: `pip install lean` ثم `lean backtest` (يحتاج Docker).
- **NautilusTrader**: `BarDataWrangler` يرفض مصفوفات pandas 3 (read-only)، فالـ bars تُبنى يدوياً في `load_bars()`.
- مصدر بيانات BTC/USDT و XRP/USDT: ملفات الاختبار في مستودع Freqtrade (`tests/testdata`).

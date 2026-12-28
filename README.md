<div align="center">

# SalviaCoTrader
### Decision-Support Assistant for the Tehran Stock Exchange

**An Android app + personal FastAPI server that collects market data (TSETMC / Codal), scores it with transparent rules, and explains every suggestion in plain language. Not a trading bot.**

![Android](https://img.shields.io/badge/Android-Kotlin%20%7C%20Compose-3DDC84?logo=android&logoColor=white)
![Backend](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)
![Deploy](https://img.shields.io/badge/Deploy-Docker%20%2B%20Runflare-2088FF?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-0A7F5A)

</div>

---

## What is this?

SalviaCoTrader gathers Iranian stock-market data, measures every symbol against **transparent, auditable rules**, and reports the outcome in simple language. Every suggestion carries its reasons, its risks and its data date — and "wait" is treated as a first-class, valuable answer.

**It is not a trading robot.** It never places orders. The final decision always belongs to the user.

## Core principles

- **Honest data:** every number is either real or explicitly labeled "no data"
- **Transparent logic:** every suggestion has documented reasons — and every rejection too
- **Measured outcomes:** suggestions are logged and later scored against reality; failures are never deleted

## How it works

### Signals
🟢 buy candidate · 🔵 hold · 🔴 exit warning · 🟡 wait · ⚪ insufficient data — each with entry range, stop-loss, target, post-commission risk/reward ratio, suggested position size, blockers and data date.

### Pre-buy filters
A symbol must pass: data freshness & history depth · tradability (not a locked queue) · liquidity · overall market regime · no fresh negative Codal disclosure · minimum 1.5 post-commission reward/risk · price-range consistency.

### AI role
The language model only **explains** the result in plain Persian. It has **no authority to change any number or decision**.

### Scorecard (real accountability)
Returns are tracked at 5 / 20 / 60 trading days after each suggestion, with target/stop-loss hit registration and comparison against the total index. Losing entries are kept, never removed.

## Backtesting (walk-forward, read-only)

```bash
python3 backend/scripts/backtest.py --db /data/bourse.db --out backend/scripts/backtest_results/
```

Walk-forward split (default 3y train / 1y rolling test), entry at next-day open, locked buy queue = no trade, 1.25% round-trip commission + 0.5% slippage. Reports include trade count, win rate, net expectancy, profit factor, max drawdown, index comparison and a ≥100-sample random baseline. The "experimental" label is only removed when: ≥100 trades, positive net expectancy, profit factor ≥1.3, better than 90th percentile of random entries.

## Tech stack

- **App:** Kotlin, Jetpack Compose
- **Server:** FastAPI + SQLite (Bearer-token auth)
- **Data:** TSETMC + Codal
- **Deploy:** Docker on Runflare, auto-deploy from `main`, version-gated signed releases (`RELEASING.md`)

## Honest limitations

> **No profit is ever guaranteed.** Past performance does not predict future results. In a locked sell queue the stop-loss may not execute. Data outages can limit analysis. This project is for personal and family use and is not investment advice or a paid signal service.

---

<div dir="rtl">

# SalviaCoTrader
### دستیار کمک‌تصمیم برای بورس و فرابورس ایران

**یک اپ اندروید به‌همراه سرور شخصی FastAPI که داده‌های بازار را از TSETMC و کدال جمع می‌کند، با قواعدی شفاف می‌سنجد و به زبان ساده توضیح می‌دهد. ربات معامله‌گر نیست و هیچ سفارشی ثبت نمی‌کند.**

## اصول

- **دادهٔ درست:** هر عدد یا واقعی است، یا صادقانه «داده نیست» نوشته می‌شود
- **منطق روشن:** هر پیشنهاد دلیل دارد و هر رد شدن هم دلیل دارد
- **سنجش نتیجه:** پیشنهادها ثبت می‌شوند و عملکردشان بعداً بررسی می‌شود؛ نتایج ناموفق حذف نمی‌شوند

## عملکرد

- سیگنال‌ها: نامزد خرید، نگه‌داشتن، هشدار خروج، صبر، دادهٔ کافی نیست — هر کدام با محدودهٔ ورود، حد ضرر، هدف، نسبت سود به ریسک پس از کارمزد، درصد پیشنهادی از سرمایه، دلیل‌ها، موانع و تاریخ داده
- ۷ فیلتر پیش از خرید (تازگی داده، نقدشوندگی، وضعیت بازار، خبر کدال، نسبت ۱٫۵ سود/ریسک و...)
- دو افق تحلیل: کوتاه‌مدت (۳ تا ۱۰ روز) و میان‌مدت (۱۵ تا ۴۵ روز)
- کارنامهٔ واقعی: بازده ۵/۲۰/۶۰ روزه، ثبت رسیدن به هدف یا حد ضرر، مقایسه با شاخص کل
- هوش مصنوعی فقط توضیح می‌دهد؛ اجازهٔ تغییر هیچ عدد یا تصمیمی ندارد
- بک‌تست Walk-Forward فقط‌خواندنی با کارمزد ۱٫۲۵٪ + slippage ۰٫۵٪ و baseline تصادفی

```bash
python3 backend/scripts/backtest.py --db /data/bourse.db --out backend/scripts/backtest_results/
```

## ساختار فنی

اپ: Kotlin و Jetpack Compose · سرور: FastAPI و SQLite · داده: TSETMC و Codal · امنیت: توکن Bearer · استقرار: Docker روی Runflare با دیپلوی خودکار از GitHub

## صداقت و محدودیت‌ها

هیچ سودی تضمین نمی‌شود. عملکرد گذشته آینده را تضمین نمی‌کند. در صف فروش ممکن است حد ضرر اجرا نشود. این پروژه برای استفادهٔ شخصی و خانوادگی ساخته شده و مشاورهٔ سرمایه‌گذاری یا سرویس سیگنال‌فروشی نیست.

> این پروژه با عشق، برای پدر ساخته شد — «عدد ساختگی نبینی. وقتی چیزی معلوم نیست، صادقانه بشنوی. و پیش از هر تصمیم، خطرش را هم ببینی.»

## مجوز

MIT — فایل [LICENSE](LICENSE).

</div>

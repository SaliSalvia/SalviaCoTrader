# راهنمای استقرار بک‌اند روی Runflare (نسخهٔ فاز ۳ + دیپلوی خودکار)

این سرویس یک بک‌اند FastAPI + SQLite است که با یک کانتینر Docker روی Runflare اجرا می‌شود:
یک سرویس، یک worker، یک replica، پایگاه داده روی دیسک دائمی `/data` و پورت از متغیر `PORT`.

**روش پیشنهادی: اتصال مستقیم مخزن GitHub به Runflare.** بعد از یک‌بار تنظیم، هر مرج/پوش روی شاخهٔ `main` به‌طور خودکار دیپلوی می‌شود و دیگر نیازی به ساخت و آپلود دستی زیپ نیست. آپلود زیپ به‌عنوان روش جایگزین باقی مانده است.

> **توجه:** جزئیات پنل Runflare (روش دقیق آپلود زیپ، مسیر دیسک دائمی، پورت و SSL) ممکن است در طول زمان تغییر کند. اگر به پنل دسترسی ندارید، این موارد را هنگام استقرار با پنل فعلی تطبیق دهید. بخش‌های وابسته به پنل با «(تأیید با پنل فعلی)» علامت خورده‌اند.

---

## مرحله ۱: ساخت سرویس در Runflare و اتصال خودکار به GitHub (تأیید با پنل فعلی)

1. وارد پنل **Runflare** شوید و یک سرویس جدید از نوع **App / Docker** بسازید.
2. منبع کد را **GitHub** انتخاب کنید:
   - اتصال GitHub را تأیید کنید و دسترسی مخزن `SaliSalvia/SalviaCoTrader` را بدهید.
   - **Branch:** `main`
   - **Root / Context:** ریشهٔ مخزن (خالی یا `/`)
   - **Dockerfile:** `Dockerfile` (در ریشه)
   - گزینهٔ **Auto Deploy / Deploy on push** را روشن کنید.
3. تنظیمات اجرا:
   - **Port:** `8000` (همان مقدار `PORT`)
   - **Replica / Worker:** `1` (جلوگیری از تداخل نوشتن SQLite)
   - منابع: کوچک‌ترین پلن کافی است (RAM واقعی حدود ۱۲۰ تا ۲۰۰ مگابایت؛ سقف‌های سند: RAM ۲٫۹GB، CPU ۱٫۴GHz، دیسک ۲٫۹GB).
4. مراحل ۲ تا ۵ همین راهنما (دیسک `/data`، متغیرهای محیطی، دامنه و SSL) را یک‌بار در پنل تنظیم کنید.

از این به بعد هر push روی `main` (از جمله مرج PRها) به‌طور خودکار ساخته و دیپلوی می‌شود. تغییرات `main` را فقط از طریق PR مرج کنید و برای جلوگیری از دیپلوی خراب، در GitHub شاخهٔ `main` را محافظت کنید (Settings → Branches → Branch protection rule) و چک‌های `Verify Backend & Docker Image` و `Test Android (unit tests)` را الزامی کنید.

### روش جایگزین: آپلود زیپ (بدون اتصال GitHub)

اگر اتصال GitHub را نمی‌خواهید، از ریشهٔ مخزن (Termux، یک خط):

```bash
bash make_deploy_zip.sh
```

خروجی دو فایل است: `salvia-deploy.zip` و `salvia-deploy.zip.sha256`.
داخل زیپ در ریشه: `Dockerfile`، `.dockerignore` و `backend/` (فقط `app/`، `scripts/`، `requirements.txt` و `entrypoint.sh`؛ بدون تست، دیتابیس، `.env`، cache و keystore).
صحت فایل را با `sha256sum salvia-deploy.zip` بررسی کنید و با محتوای فایل `.sha256` تطبیق دهید، سپس آن را در پنل Runflare آپلود کنید.

---

## مرحله ۲: دیسک دائمی و مسیرها (تأیید با پنل فعلی)

---

در تنظیمات سرویس یک **Volume / Disk** بسازید و آن را دقیقاً روی `/data` مانت کنید:

- `DB_PATH=/data/bourse.db` : پایگاه داده SQLite
- `BACKUP_DIR=/data/backups` : پشتیبان‌های gz محلی (فقط وقتی ارسال به بله ناموفق باشد؛ حداکثر ۳ نسخه)
- `LOG_DIR=/data/logs` : لاگ چرخشی برنامه (`bourse.log`، چرخش در ۵ مگابایت، حداکثر ۳ فایل)

اسکریپت `backend/entrypoint.sh` دسترسی نوشتن `/data` را هنگام بالا آمدن تنظیم می‌کند. اگر `LOG_DIR` قابل نوشتن نباشد، برنامه فقط روی stdout لاگ می‌دهد (Docker مدیریت می‌کند).

---

## مرحله ۳: متغیرهای محیطی

الزامی‌ها (بدون `API_ACCESS_TOKEN` سرور در حالت production عمداً بالا نمی‌آید):

| متغیر | مقدار | الزامی |
| --- | --- | --- |
| `ENVIRONMENT` | `production` | بله |
| `DB_PATH` | `/data/bourse.db` | بله |
| `PORT` | `8000` | بله |
| `API_ACCESS_TOKEN` | یک رشتهٔ تصادفی بلند (همان مقدار را در GitHub Secret با نام `API_TOKEN` بگذارید) | بله |
| `ENABLE_SCHEDULER` | `true` | بله |

اختیاری‌ها (پیش‌فرض‌ها در `backend/.env.example`):

| متغیر | پیش‌فرض | کاربرد |
| --- | --- | --- |
| `MIN_VALUE_RIAL` | `5000000000` | حداقل میانهٔ ارزش معاملات ۲۰ روزه (ریال) |
| `MAX_STOP_DIST_PCT` | `8.0` | حداکثر فاصلهٔ مجاز حد ضرر از قیمت (درصد) |
| `BACKUP_DIR` | `/data/backups` | مسیر پشتیبان‌های محلی |
| `LOCAL_BACKUP_MAX_FILES` | `3` | حداکثر نسخه‌های پشتیبان محلی |
| `LOG_DIR` | `/data/logs` | مسیر لاگ چرخشی |
| `LOG_MAX_MB` | `5` | سقف هر فایل لاگ |
| `LOG_BACKUP_COUNT` | `3` | تعداد فایل‌های پشتیبان لاگ |
| `LEDGER_EXPERIMENTAL_LABEL` | `true` | برچسب «آزمایشی»؛ خاموش کردن فقط تصمیم مالک پس از برقرار شدن شرط گام ۳.۳ |
| `BRSAPI_KEY` | خالی | پشتیبان تابلوی بازار و نرخ طلا/دلار |
| `CF_WORKER_URL` / `CF_WORKER_SECRET` | خالی | توضیح فارسی با Gemini از مسیر واسط |
| `DOMESTIC_AI_BASE_URL` / `DOMESTIC_AI_API_KEY` | خالی | درگاه هوش مصنوعی ایرانی سازگار با OpenAI |
| `TAVILY_API_KEY` | خالی | جستجوی تکمیلی اخبار |
| `BALE_BOT_TOKEN` / `BALE_CHAT_ID` | خالی | هشدار حد ضرر و هدف + پشتیبان شبانه در بله |

> `API_ACCESS_TOKEN` سرور و `API_TOKEN` بیلد اپ باید دقیقاً یکی باشند. همهٔ مسیرهای `/api/v1/*` توکن Bearer می‌خواهند و بدون توکن `401` برمی‌گردند. تنها استثنا `/api/v1/system/health` است: بدون هدر Authorization فقط پاسخ حداقلی liveness (`status`، `version`، `disk_free_gb`، `process_started_at_utc`، `checked_at_utc`) برمی‌گرداند؛ گزارش دیسک/دیتابیس، وضعیت سرویس‌ها و لات‌های بدون حد ضرر فقط با توکن معتبر دیده می‌شوند و توکن اشتباه `401` می‌گیرد.

---

## مرحله ۴: دامنه و SSL (تأیید با پنل فعلی)

1. در بخش Domains سرویس، زیردامنه را اضافه کنید؛ مثلاً `api.yourdomain.ir`.
2. رکورد DNS نمایش‌داده‌شده را در پنل دامنه ثبت کنید.
3. پس از فعال شدن SSL، سلامت سرور را بررسی کنید (بدون توکن، باید `200` با `"status":"ok"` و بدون افشای `storage`/`providers` بدهد).

---

## مرحله ۵: smoke test بعد از استقرار

### بررسی خودکار بعد از هر دیپلوی (workflow)

workflow `.github/workflows/runflare-deploy.yml` با هر push روی `main` (تغییر در `backend/`، `Dockerfile`، `.dockerignore` یا خود فایل‌های workflow) اجرا می‌شود:

1. اگر Secret اختیاری `RUNFLARE_DEPLOY_HOOK` تنظیم شده باشد، آن را صدا می‌زند (برای پنل‌هایی که Deploy Hook دارند)؛ در غیر این صورت به دیپلوی خودکار GitHub در Runflare تکیه می‌کند.
2. **انتظار برای جایگزینی واقعی نسخه:** پاسخ `/api/v1/system/health` شامل `process_started_at_utc` است؛ یعنی زمانی که پردازش فعلی سرور شروع به کار کرده و با هر دیپلوی/ری‌استارت عوض می‌شود. workflow ابتدا مقدار فعلی را می‌خواند و حداکثر ۷ دقیقه (۴۲۰ ثانیه، هر ۱۵ ثانیه یک بار) منتظر می‌ماند تا health سالم باشد و `process_started_at_utc` **عوض شود**. اگر نسخهٔ قدیمی هنوز پاسخ بدهد، منتظر می‌ماند. اگر دیپلوی قبل از شروع بررسی تمام شده باشد (زمان شروع پردازش جدیدتر یا مساوی زمان push باشد؛ `repository.pushed_at` از GitHub)، بلافاصله ادامه می‌دهد. اگر نسخهٔ قدیمی این فیلد را نداشته باشد، منتظر می‌ماند تا فیلد در پاسخ ظاهر شود. در اجرای دستی با `workflow_dispatch` زمان push وجود ندارد، پس فقط منتظر سالم بودن سرویس می‌ماند و smoke test را روی نسخهٔ فعلی اجرا می‌کند.
3. اگر تا پایان این مهلت `process_started_at_utc` عوض نشود (دیپلوی انجام نشده یا شکست خورده)، workflow با خطای واضح قرمز می‌شود و smoke test اصلاً اجرا نمی‌شود.
4. بعد از تأیید پردازش جدید، اسکریپت `backend/scripts/deploy_smoke_test.py` را با `API_BASE_URL` و `API_TOKEN` (و `--expected-version` برابر نسخهٔ بک‌اند در مخزن) اجرا می‌کند: سلامت عمومی حداقلی و `process_started_at_utc`، سلامت احراز هویت‌شده و گزارش دیسک، وضعیت TSETMC و کدال از خود سرور، `401` بدون توکن و با توکن اشتباه، تطابق نسخه، کارنامهٔ per-action. اگر `API_BASE_URL` با `https://` شروع نشود workflow قبل از ارسال توکن قرمز می‌شود.

برای فعال شدن این بررسی، فقط این Secretها را در GitHub → Settings → Secrets and variables → Actions داشته باشید (همان‌هایی که برای ساخت APK هم لازم‌اند):

- `API_BASE_URL` : مثل `https://api.yourdomain.ir`
- `API_TOKEN` : همان `API_ACCESS_TOKEN` سرور
- `RUNFLARE_DEPLOY_HOOK` (اختیاری): لینک Deploy Hook پنل Runflare، اگر موجود است

اگر این Secretها هنوز تنظیم نشده باشند، workflow با یک پیام اطلاع‌رسانی (notice) رد می‌شود و بقیهٔ چک‌ها سبز می‌مانند. اجرای دستی از تب Actions → «Runflare Post-Deploy Smoke Test» → Run workflow هم ممکن است.

> نکته: چون Runflare خودش دیپلوی را انجام می‌دهد، این workflow فقط بعد از دیدن `process_started_at_utc` جدید smoke test را اجرا می‌کند؛ پس هیچ‌وقت نسخهٔ قدیمی را به‌جای نسخهٔ جدید تأیید نمی‌کند. اگر build روی Runflare بیشتر از ۷ دقیقه طول بکشد، workflow قرمز می‌شود؛ بعد از تمام شدن دیپلوی، آن را دستی دوباره اجرا کنید (یا `WAIT_TIMEOUT_SECONDS` را در فایل workflow بیشتر کنید).

### اجرای دستی smoke test

اسکریپت `deploy_smoke_test.py` فقط با کتابخانهٔ استاندارد پایتون کار می‌کند. جای `<TOKEN>` همان `API_ACCESS_TOKEN` است.

بررسی کامل (سلامت عمومی حداقلی، سلامت احراز هویت‌شده و گزارش دیسک، وضعیت TSETMC و کدال از خود سرور، `401` بدون توکن/با توکن اشتباه، کارنامه per-action و برچسب آزمایشی، تطابق نسخه و در صورت دادن `--symbol` یک تحلیل زنده با متد `POST`):

```bash
python3 backend/scripts/deploy_smoke_test.py --base-url https://api.yourdomain.ir --token "$API_TOKEN" --symbol 46348559193224090 --expected-version 2.3.0
```

> اسکریپت فقط با `https://` (یا `http://localhost` برای توسعهٔ محلی) کار می‌کند تا توکن در شبکهٔ باز ارسال نشود.

بررسی ماندگاری داده بعد از restart (دو مرحله):

```bash
python3 backend/scripts/deploy_smoke_test.py --base-url https://api.yourdomain.ir --token "$API_TOKEN" --mode persist-mark
```

سرویس را از پنل Runflare ری‌استارت کنید، سپس:

```bash
python3 backend/scripts/deploy_smoke_test.py --base-url https://api.yourdomain.ir --token "$API_TOKEN" --mode persist-check
```

اگر مرحلهٔ `persist-check` سبز شود، یعنی SQLite روی `/data` ماندگار است؛ لات نشانگر هم در پایان پاک می‌شود.

---

## مرحله ۶: پر کردن تاریخچه و بک‌تست

یک‌بار تاریخچهٔ روزانه (`market_history`) را پر کنید (قابل ادامه؛ هر نماد تمام‌شده در `backfill_progress` ثبت می‌شود):

```bash
python3 backend/scripts/backfill_history.py --db /data/bourse.db --days 1250
```

بعد از پر شدن حداقل سه سال داده، بک‌تست Walk-Forward را اجرا کنید (فقط‌خواندنی؛ روی سرور production اجرا نمی‌شود):

```bash
python3 backend/scripts/backtest.py --db /data/bourse.db --out backend/scripts/backtest_results/
```

بعد از اولین اجرا، jobهای زمان‌بندی‌شدهٔ تهران کار را ادامه می‌دهند: ۰۸:۴۵ رفرش کش صبحگاهی، ۱۳:۰۰ به‌روزرسانی افزایشی تاریخچه بعد از بسته شدن بازار، ۱۴:۰۰ ارزیابی کارنامه (بازده ۵/۲۰/۶۰ روزه و برخورد هدف/حد ضرر)، ۲۳:۳۰ پاکسازی خبرهای قدیمی‌تر از ۶۰ روز + پشتیبان شبانه + چرخش پشتیبان محلی، جمعه ۱۰:۰۰ پر کردن شکاف‌های تاریخچه.

---

## مرحله ۷: ساخت و نصب اپلیکیشن اندروید

1. در GitHub مخزن → Settings → Secrets and variables → Actions این ۵ Secret را ثبت کنید:
   `KEYSTORE_BASE64`، `STORE_PASSWORD`، `KEY_PASSWORD` (alias=`upload`)، `API_BASE_URL` (مثل `https://api.yourdomain.ir` و حتماً https) و `API_TOKEN` (همان `API_ACCESS_TOKEN` سرور).
   دستورهای تک‌خطی Termux برای ساخت keystore، پشتیبان‌گیری و ثبت هر ۵ Secret در [RELEASING.md](RELEASING.md) آمده است. keystore و رمزها را هرگز در Git قرار ندهید و همیشه پشتیبان آفلاین داشته باشید.
2. **چرخهٔ انتشار:** بعد از مرج روی `main`، tag نسخه را بزنید (مثلاً `v2.3.0`) تا workflow «Build & Release Android APK» تست‌ها و تطابق tag با `versionName` را بررسی کند، APK امضاشده را با R8 بسازد، با `apksigner`/`aapt` تأیید کند و GitHub Release را با `SalviaCoTrader-v<version>.apk`، `iniki-vase-baba-release.apk` و `SHA256SUMS.txt` منتشر کند. جزئیات کامل در [RELEASING.md](RELEASING.md).
   - در PRها فقط تست‌های واحد اندروید اجرا می‌شود و بخش APK امضاشده تا وقتی Secretها کامل نشده‌اند با پیام اطلاع‌رسانی رد (skip) می‌شود؛ روی `main` یا tag `v*` اگر هر یک از ۵ Secret نبود، build با خطای واضح قرمز می‌شود.
3. اپ در نسخهٔ release به‌صورت پیش‌فرض Live است؛ آدرس سرور از `API_BASE_URL` و توکن از `API_TOKEN` داخل برنامه قرار می‌گیرد و در «کارنامه و سلامت ← سلامت API و سرور» هم قابل تغییر است (در نسخهٔ release فقط آدرس `https://` پذیرفته می‌شود).

---

## عیب‌یابی سریع

- **کندی نصب پکیج در بیلد:** در Build Args رانفلر، `PIP_INDEX_URL` را روی میرور ایرانی PyPI تنظیم کنید.
- **بررسی سلامت بیلد قبل از دیپلوی:** workflow `.github/workflows/backend-verify.yml` با هر تغییر در `backend/` تست‌های پایتون و ساخت ایمیج Docker را بررسی می‌کند.
- **دیپلوی خودکار انجام نشد؟** در پنل Runflare اتصال GitHub، شاخهٔ `main`، مسیر `Dockerfile` و گزینهٔ Auto Deploy را بررسی کنید و لاگ بیلد همان push را ببینید.
- **workflow بعد از دیپلوی قرمز شد؟** خطای `deploy_smoke_test.py` را بخوانید (معمولاً health، توکن ناهماهنگ `API_TOKEN` با `API_ACCESS_TOKEN`، یا قطعی موقت TSETMC/کدال).
- **گزارش مصرف دیسک:** پاسخ احراز هویت‌شدهٔ `/api/v1/system/health` (با هدر `Authorization: Bearer <API_TOKEN>`) شامل `storage` است: فضای آزاد/کل/درصد مصرف دیسک، حجم دیتابیس، حجم و تعداد پشتیبان‌های محلی، تعداد ردیف‌های تاریخچه و کارنامه. پاسخ بدون توکن فقط `status`، `version`، `disk_free_gb`، `process_started_at_utc` و `checked_at_utc` دارد.
- **کارنامه:** `GET /api/v1/ledger/performance` آمار سطح بالا را فقط از `BUY_CANDIDATE` می‌سازد و تفکیک همهٔ actionها (`BUY_CANDIDATE`، `WAIT`، `NO_DATA` و…) را در `by_action` برمی‌گرداند؛ وضعیت برچسب «آزمایشی» در `experimental_label` است.
- **استریم زنده SSE:** بک‌اند هدر `X-Accel-Buffering: no` را ارسال می‌کند تا رویدادهای زنده پشت پروکسی گیر نکنند.

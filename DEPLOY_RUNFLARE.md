# راهنمای استقرار بک‌اند روی Runflare (نسخهٔ فاز ۳)

این سرویس یک بک‌اند FastAPI + SQLite است که با یک کانتینر Docker روی Runflare اجرا می‌شود:
یک سرویس، یک worker، یک replica، پایگاه داده روی دیسک دائمی `/data` و پورت از متغیر `PORT`.

> **توجه:** جزئیات پنل Runflare (روش دقیق آپلود زیپ، مسیر دیسک دائمی، پورت و SSL) ممکن است در طول زمان تغییر کند. اگر به پنل دسترسی ندارید، این موارد را هنگام استقرار با پنل فعلی تطبیق دهید. بخش‌های وابسته به پنل با «(تأیید با پنل فعلی)» علامت خورده‌اند.

---

## مرحله ۱: ساخت بستهٔ استقرار

از ریشهٔ مخزن (Termux، یک خط):

```bash
bash make_deploy_zip.sh
```

خروجی دو فایل است: `salvia-deploy.zip` و `salvia-deploy.zip.sha256`.
داخل زیپ در ریشه: `Dockerfile`، `.dockerignore` و `backend/` (فقط `app/`، `scripts/`، `requirements.txt` و `entrypoint.sh`؛ بدون تست، دیتابیس، `.env`، cache و keystore).
صحت فایل را با `sha256sum salvia-deploy.zip` بررسی کنید و با محتوای فایل `.sha256` تطبیق دهید.

---

## مرحله ۲: ساخت سرویس در Runflare (تأیید با پنل فعلی)

1. وارد پنل **Runflare** شوید و یک سرویس جدید از نوع **App / Docker** بسازید.
2. منبع کد را یکی از این دو انتخاب کنید:
   - **آپلود مستقیم زیپ (drag & drop):** فایل `salvia-deploy.zip` را آپلود کنید.
   - **اتصال مخزن گیت‌هاب:** شاخهٔ `main` را وصل کنید؛ Runflare خودش `Dockerfile` ریشه را تشخیص می‌دهد.
3. تنظیمات اجرا:
   - **Port:** `8000` (همان مقدار `PORT`)
   - **Replica / Worker:** `1` (جلوگیری از تداخل نوشتن SQLite)
   - منابع: کوچک‌ترین پلن کافی است (RAM واقعی حدود ۱۲۰ تا ۲۰۰ مگابایت؛ سقف‌های سند: RAM ۲٫۹GB، CPU ۱٫۴GHz، دیسک ۲٫۹GB).

---

## مرحله ۳: دیسک دائمی و مسیرها (تأیید با پنل فعلی)

در تنظیمات سرویس یک **Volume / Disk** بسازید و آن را دقیقاً روی `/data` مانت کنید:

- `DB_PATH=/data/bourse.db` : پایگاه داده SQLite
- `BACKUP_DIR=/data/backups` : پشتیبان‌های gz محلی (فقط وقتی ارسال به بله ناموفق باشد؛ حداکثر ۳ نسخه)
- `LOG_DIR=/data/logs` : لاگ چرخشی برنامه (`bourse.log`، چرخش در ۵ مگابایت، حداکثر ۳ فایل)

اسکریپت `backend/entrypoint.sh` دسترسی نوشتن `/data` را هنگام بالا آمدن تنظیم می‌کند. اگر `LOG_DIR` قابل نوشتن نباشد، برنامه فقط روی stdout لاگ می‌دهد (Docker مدیریت می‌کند).

---

## مرحله ۴: متغیرهای محیطی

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

> `API_ACCESS_TOKEN` سرور و `API_TOKEN` بیلد اپ باید دقیقاً یکی باشند. همهٔ مسیرهای `/api/v1/*` به‌جز `/api/v1/system/health` (عمومی برای healthcheck) توکن Bearer می‌خواهند؛ بدون توکن `401` برمی‌گردد.

---

## مرحله ۵: دامنه و SSL (تأیید با پنل فعلی)

1. در بخش Domains سرویس، زیردامنه را اضافه کنید؛ مثلاً `api.yourdomain.ir`.
2. رکورد DNS نمایش‌داده‌شده را در پنل دامنه ثبت کنید.
3. پس از فعال شدن SSL، سلامت سرور را بررسی کنید (بدون توکن، باید `200` با `"status":"ok"` بدهد).

---

## مرحله ۶: smoke test بعد از استقرار

اسکریپت `deploy_smoke_test.py` فقط با کتابخانهٔ استاندارد پایتون کار می‌کند. جای `<TOKEN>` همان `API_ACCESS_TOKEN` است.

بررسی کامل (health، گزارش دیسک، وضعیت TSETMC و کدال از خود سرور، `401` بدون توکن، کارنامه per-action و برچسب آزمایشی، و در صورت دادن `--symbol` یک تحلیل زنده):

```bash
python3 backend/scripts/deploy_smoke_test.py --base-url https://api.yourdomain.ir --token "$API_TOKEN" --symbol 46348559193224090
```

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

## مرحله ۷: پر کردن تاریخچه و بک‌تست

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

## مرحله ۸: ساخت و نصب اپلیکیشن اندروید

1. در GitHub مخزن → Settings → Secrets and variables → Actions این ۵ Secret را ثبت کنید:
   `KEYSTORE_BASE64`، `STORE_PASSWORD`، `KEY_PASSWORD` (alias=`upload`)، `API_BASE_URL` (مثل `https://api.yourdomain.ir`) و `API_TOKEN` (همان `API_ACCESS_TOKEN` سرور).
   اگر keystore ندارید، یک‌بار با `keytool -genkeypair -keystore upload-key.jks -alias upload -keyalg RSA -keysize 2048 -validity 10000` بسازید، از آن و رمزها پشتیبان بگیرید و با `base64 -w0 upload-key.jks` مقدار `KEYSTORE_BASE64` را بسازید. keystore و رمزها را هرگز در Git قرار ندهید.
2. workflow «Build Installable Android APK» را اجرا کنید (یا tag `v*` بزنید). APK امضاشدهٔ release از بخش Artifacts قابل دانلود است و با همان keystore ثابت روی نسخهٔ قبلی نصب می‌شود.
3. اپ در نسخهٔ release به‌صورت پیش‌فرض Live است؛ آدرس سرور از `API_BASE_URL` و توکن از `API_TOKEN` داخل برنامه قرار می‌گیرد و در «کارنامه و سلامت ← سلامت API و سرور» هم قابل تغییر است.

---

## عیب‌یابی سریع

- **کندی نصب پکیج در بیلد:** در Build Args رانفلر، `PIP_INDEX_URL` را روی میرور ایرانی PyPI تنظیم کنید.
- **بررسی سلامت بیلد قبل از دیپلوی:** workflow `.github/workflows/backend-verify.yml` با هر تغییر در `backend/` تست‌های پایتون و ساخت ایمیج Docker را بررسی می‌کند.
- **گزارش مصرف دیسک:** پاسخ `/api/v1/system/health` شامل `storage` است: فضای آزاد/کل/درصد مصرف دیسک، حجم دیتابیس، حجم و تعداد پشتیبان‌های محلی، تعداد ردیف‌های تاریخچه و کارنامه.
- **کارنامه:** `GET /api/v1/ledger/performance` آمار سطح بالا را فقط از `BUY_CANDIDATE` می‌سازد و تفکیک همهٔ actionها (`BUY_CANDIDATE`، `WAIT`، `NO_DATA` و…) را در `by_action` برمی‌گرداند؛ وضعیت برچسب «آزمایشی» در `experimental_label` است.
- **استریم زنده SSE:** بک‌اند هدر `X-Accel-Buffering: no` را ارسال می‌کند تا رویدادهای زنده پشت پروکسی گیر نکنند.

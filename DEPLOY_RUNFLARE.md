# راهنمای دیپلوی ساده و حرفه‌ای بک‌اند روی رانفلر (Runflare)

این پروژه طوری تنظیم شده که با **اتصال مستقیم مخزن گیت‌هاب به رانفلر** (بدون نیاز به دستور سرور یا تنظیم دستی Nginx) در کمتر از ۵ دقیقه بالا بیاید و با هر `git push` جدید به‌صورت خودکار به‌روز شود.

---

## مرحله ۱: ساخت سرویس در رانفلر
1. وارد پنل **Runflare** شوید ← یک **سرویس جدید (App / Docker)** بسازید.
2. منبع کد را **GitHub** انتخاب کرده و همین ریپازیتوری (شاخه `main`) را متصل کنید.
3. رانفلر به‌صورت خودکار فایل **`Dockerfile`** در ریشه پروژه را تشخیص می‌دهد (به‌کمک `.dockerignore` فقط پوشه کم‌حجم `backend/` در کانتینر کپی می‌شود تا بیلد خیلی سریع باشد).
4. تنظیمات پورت و اجرا:
   - **پورت (Port):** `8000`
   - **تعداد Replica / Worker:** `1` (برای جلوگیری از تداخل نوشتن در SQLite و مصرف کم رم)
   - **منابع پیشنهادی:** کوچک‌ترین پلن فعال (مصرف رم واقعی حدود `120–200 MB` است).

---

## مرحله ۲: اتصال حافظه ماندگار (Persistent Volume) — مهم
در تنظیمات سرویس رانفلر یک **Volume / Disk** بسازید و آن را دقیقاً در این مسیر Mount کنید:
- **Mount Path:** `/data`

> فایل `backend/entrypoint.sh` به‌صورت خودکار دسترسی نوشتن روی `/data` را تنظیم می‌کند تا اطلاعات پرتفوی، کارنامه ۵/۲۰/۶۰ روزه و کش تحلیل‌ها در ری‌دیپلوی‌ها پاک نشوند.

---

## مرحله ۳: متغیرهای محیطی (Environment Variables)
برای شروع، **این ۵ مورد الزامی است** (بدون `API_ACCESS_TOKEN` سرور در حالت `production` اصلاً بالا نمی‌آید):

```env
ENVIRONMENT=production
DB_PATH=/data/bourse.db
PORT=8000
ENABLE_SCHEDULER=true
API_ACCESS_TOKEN=<یک رشته تصادفی بلند؛ همان مقدار را در GitHub Secret با نام API_TOKEN بگذارید>
```

سپس هرکدام از کلیدهای اختیاری زیر را که داشتید اضافه کنید (لیست کامل در `backend/.env.example`):

| متغیر | کاربرد |
| --- | --- |
| `BRSAPI_KEY` | پشتیبان دوم تابلوی بورس، نرخ طلا/دلار و شاخص‌ها |
| `CF_WORKER_URL` و `CF_WORKER_SECRET` | اتصال به Gemini Flash از سرور ایران (بهترین مسیر AI) |
| `DOMESTIC_AI_BASE_URL` و `DOMESTIC_AI_API_KEY` | درگاه هوش مصنوعی ایرانی سازگار با OpenAI |
| `TAVILY_API_KEY` | جستجوی تکمیلی اخبار وقتی RSS پوشش ندهد |
| `BALE_BOT_TOKEN` و `BALE_CHAT_ID` | هشدار حد ضرر در ساعات بازار + بک‌آپ شبانه دیتابیس در بله |

> **نکته مهم:** نسخه ۲.۲.۰ اپلیکیشن اندروید هدر `Authorization: Bearer <API_TOKEN>` را به همه درخواست‌ها (REST و SSE) اضافه می‌کند. `API_ACCESS_TOKEN` سرور و `API_TOKEN` بیلد اپ باید دقیقاً یکی باشند. اگر token خالی باشد، سرور production هنگام startup با خطای `API_ACCESS_TOKEN is required in production` متوقف می‌شود.

---

## مرحله ۴: اتصال دامنه `.ir` و SSL رایگان
1. در بخش **Domains** سرویس رانفلر، یک زیردامنه تمیز اضافه کنید؛ مثلاً: `api.yourdomain.ir`
2. رکورد DNS نمایش‌داده‌شده توسط رانفلر (`CNAME` یا `A`) را در پنل DNS دامنه خود (مثلاً ابر آروان یا پنل DNS دامنه `.ir`) ثبت کنید.
3. پس از فعال شدن SSL خودکار رانفلر، سلامت سرور را با token بررسی کنید:
   `curl -H "Authorization: Bearer $API_ACCESS_TOKEN" https://api.yourdomain.ir/api/v1/system/health`
   اگر پاسخ JSON با `"status": "ok"` دیدید، سرور آماده است. درخواست بدون token باید `401` برگرداند (مسیر عمومی فقط `/api/v1/system/health` است؛ بقیه مسیرها token می‌خواهند).

---

## مرحله ۵: ساخت و نصب اپلیکیشن اندروید
1. در GitHub ریپو → Settings → Secrets and variables → Actions این ۵ Secret را ثبت کنید: `KEYSTORE_BASE64`، `STORE_PASSWORD`، `KEY_PASSWORD` (alias=`upload`)، `API_BASE_URL` (مثل `https://api.yourdomain.ir`) و `API_TOKEN` (همان `API_ACCESS_TOKEN` سرور). اگر keystore ندارید، یک‌بار با `keytool -genkeypair -keystore upload-key.jks -alias upload -keyalg RSA -keysize 2048 -validity 10000` بسازید، از آن پشتیبان بگیرید و با `base64 -w0 upload-key.jks` مقدار `KEYSTORE_BASE64` را بسازید.
2. ورک‌فلوی «Build Installable Android APK» را اجرا کنید (یا tag `v*` بزنید). APK امضاشدهٔ release از بخش Artifacts قابل دانلود است و چون همیشه با همان keystore امضا می‌شود، روی نسخه قبلی نصب می‌شود و پرتفوی سرور دست‌نخورده می‌ماند.
3. اپ در نسخه release به‌صورت پیش‌فرض در حالت Live است؛ آدرس سرور از `API_BASE_URL` و token از `API_TOKEN` داخل برنامه قرار می‌گیرد. اگر آدرس را عوض کردید، در تب **«کارنامه و سلامت» ← «سلامت API و سرور»** ذخیره کنید.

---

## عیب‌یابی سریع
- **کندی یا تایم‌اوت نصب پکیج در بیلد:** در بخش Build Args رانفلر، متغیر `PIP_INDEX_URL` را روی یک میرور ایرانی PyPI تنظیم کنید؛ نیازی به تغییر `Dockerfile` نیست.
- **بررسی سلامت بیلد قبل از دیپلوی:** ورک‌فلوی `.github/workflows/backend-verify.yml` به‌صورت خودکار با هر تغییر در `backend/` یا `Dockerfile` تست‌های پایتون و ساخت ایمیج داکر را بررسی می‌کند. (این ورک‌فلوی قدیمی سرور را با `ENVIRONMENT` پیش‌فرض `development` بالا می‌آورد؛ در production همیشه `ENVIRONMENT=production` و `API_ACCESS_TOKEN` را تنظیم کنید.)
- **اسکنر و تاریخچه:** پس از اولین استقرار، اسکریپت `backend/scripts/backfill_history.py` را یک‌بار اجرا کنید تا جدول `market_history` پر شود؛ jobهای ۱۳:۰۰ (به‌روزرسانی افزایشی) و جمعه ۱۰:۰۰ (پر کردن شکاف‌ها) به وقت تهران کار را ادامه می‌دهند.
- **استریم زنده SSE:** بک‌اند هدر `X-Accel-Buffering: no` را ارسال می‌کند تا رویدادهای لحظه‌ای پیشنهادات داغ پشت پروکسی رانفلر گیر نکنند.

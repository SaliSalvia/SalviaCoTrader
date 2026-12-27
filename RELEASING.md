# چرخهٔ انتشار نسخه (Release Cycle)

این مخزن برای انتشار نسخهٔ اندروید و به‌روزرسانی بک‌اند یک چرخهٔ خودکار دارد:

1. نسخه در فایل‌های پروژه هماهنگ می‌شود (`scripts/check_versions.py`).
2. با push یک tag با الگوی `v*` (مثلاً `v2.3.0`)، workflow «Build & Release Android APK» اجرا می‌شود:
   - **job تست:** تست‌های واحد و Robolectric + بررسی هماهنگی نسخه‌ها؛ tag باید دقیقاً برابر `v<versionName>` باشد.
   - **job بیلد:** با ۵ GitHub Secret، keystore را باز می‌کند، رمز/alias را با `keytool` بررسی می‌کند، `assembleRelease` (R8 + shrinkResources) می‌سازد، امضا و متادیتای APK را با `apksigner` و `aapt` تأیید می‌کند (package، versionCode، versionName)، `SHA256SUMS.txt` می‌سازد و artifact را آپلود می‌کند.
   - **job انتشار:** فقط روی tag و بعد از موفقیت بیلد، یک GitHub Release با APK نسخه‌دار، APK با نام ثابت و فایل checksum منتشر می‌کند و release notes را از کامیت‌ها/PRها می‌سازد.
3. Runflare با push روی `main` بک‌اند را دیپلوی می‌کند و workflow «Runflare Post-Deploy Smoke Test» پردازش جدید را از روی `process_started_at_utc` تشخیص می‌دهد و smoke test (از جمله تطابق `health.version` با نسخهٔ مخزن) را اجرا می‌کند.

فایل‌های خروجی Release:

- `SalviaCoTrader-v<version>.apk` (نام نسخه‌دار؛ برای آرشیو)
- `iniki-vase-baba-release.apk` (نام ثابت؛ برای لینک دانلود همیشگی)
- `SHA256SUMS.txt`

همهٔ APKها با یک keystore ثابت (`alias=upload`) امضا می‌شوند تا نسخهٔ جدید روی نسخهٔ قبلی نصب شود.

---

## ۱) پیش‌نیازها (یک‌بار)

- GitHub CLI متصل به حساب: `gh auth status`
- ابزار امضا روی Termux: `pkg install -y openjdk-21 gh`
- مخزن باید ۵ Secret داشته باشد: `KEYSTORE_BASE64`، `STORE_PASSWORD`، `KEY_PASSWORD`، `API_BASE_URL`، `API_TOKEN`.
  اگر Secret `RUNFLARE_DEPLOY_HOOK` هم باشد (اختیاری) workflow بعد از دیپلوی آن را صدا می‌زند.

### ساخت keystore و ثبت Secretها در Termux (هر دستور یک خط)

> ⚠️ فایل keystore و رمز آن هویت امضای اپ شماست. آن‌ها را آفلاین (جایی بیرون از گوشی/مخزن) پشتیبان بگیرید. اگر keystore گم شود، نسخه‌های بعدی روی نسخهٔ نصب‌شده به‌روزرسانی نمی‌شوند. این فایل‌ها در `.gitignore` هستند و هرگز نباید در Git بروند.

از ریشهٔ مخزن اجرا کنید (نام کاربری/ریپو در دستورها `SaliSalvia/SalviaCoTrader` است):

1) ساخت رمز تصادفی و keystore (نوع PKCS12 با alias `upload`؛ رمز store و key یکی است):

```bash
PW=$(head -c 32 /dev/urandom | base64 | tr -d '/+=\n' | cut -c1-24); printf '%s' "$PW" > upload-key.pass; chmod 600 upload-key.pass; keytool -genkeypair -keystore upload-key.jks -storetype PKCS12 -alias upload -keyalg RSA -keysize 2048 -validity 10000 -storepass "$PW" -keypass "$PW" -dname "CN=SalviaCoTrader, O=SaliSalvia, C=IR"
```

2) پشتیبان‌گیری از keystore و رمز (اگر `~/storage/shared` فعال نیست، از `termux-setup-storage` استفاده کنید یا دستی به حافظهٔ بیرونی کپی کنید):

```bash
mkdir -p ~/storage/shared/SalviaCoTrader-signing 2>/dev/null; cp upload-key.jks upload-key.pass ~/storage/shared/SalviaCoTrader-signing/ 2>/dev/null || cp upload-key.jks upload-key.pass ~/
```

3) ثبت Secretهای امضا:

```bash
base64 upload-key.jks | tr -d '\n' > upload-key.jks.base64 && gh secret set KEYSTORE_BASE64 --repo SaliSalvia/SalviaCoTrader < upload-key.jks.base64
```

```bash
gh secret set STORE_PASSWORD --repo SaliSalvia/SalviaCoTrader < upload-key.pass
```

```bash
gh secret set KEY_PASSWORD --repo SaliSalvia/SalviaCoTrader < upload-key.pass
```

4) ثبت آدرس سرور (باید واقعی و با `https://` باشد؛ آدرس placeholder رد می‌شود):

```bash
gh secret set API_BASE_URL --repo SaliSalvia/SalviaCoTrader --body "https://api.yourdomain.ir"
```

5) ثبت توکن API؛ این مقدار باید **دقیقاً همان** `API_ACCESS_TOKEN` تنظیم‌شده در پنل Runflare باشد. برای اینکه رمز در تاریخچهٔ شل ذخیره نشود، آن را تعاملی وارد کنید:

```bash
read -rsp "API_ACCESS_TOKEN (same as Runflare): " API_TOKEN && echo && gh secret set API_TOKEN --repo SaliSalvia/SalviaCoTrader --body "$API_TOKEN" && unset API_TOKEN
```

6) پاک کردن فایل base64 موقت و بررسی Secretها:

```bash
rm -f upload-key.jks.base64 && gh secret list --repo SaliSalvia/SalviaCoTrader
```

باید ۵ نام `KEYSTORE_BASE64`، `STORE_PASSWORD`، `KEY_PASSWORD`، `API_BASE_URL`، `API_TOKEN` را ببینید. `upload-key.jks` و `upload-key.pass` را نگه دارید (پشتیبان آفلاین)، ولی هرگز commit یا در چت ارسال نکنید.

---

## ۲) انتشار یک نسخهٔ جدید (هر بار)

### الف) هماهنگی نسخه (قبل از مرج PR)

نسخه باید در این فایل‌ها یکی باشد (اسکریپت `scripts/check_versions.py` این را در CI بررسی می‌کند):

- `app/build.gradle.kts`: `versionName = "X.Y.Z"` و `versionCode` (هر ریلیز یکی بیشتر؛ مثلاً ۳ برای 2.3.0)
- `backend/app/config.py`: `app_version: str = "X.Y.Z"`
- `backend/app/schemas.py`: `ENGINE_VERSION = "X.Y.Z"`
- پیش‌فرض‌های Kotlin: `val engineVersion: String = "X.Y.Z"` در `BourseApiClient.kt` و `BourseModels.kt`

بررسی محلی (یک خط):

```bash
python3 scripts/check_versions.py --tag v2.3.0
```

### ب) بعد از مرج PR روی `main`، ساخت tag و انتشار

```bash
git checkout main && git pull && python3 scripts/check_versions.py --tag v2.3.0 && git tag -a v2.3.0 -m "SalviaCoTrader v2.3.0" && git push origin v2.3.0
```

سپس اجرای workflow را تماشا کنید و Release را ببینید:

```bash
gh run list --repo SaliSalvia/SalviaCoTrader --workflow build-android-apk.yml --limit 3
```

```bash
gh run watch --repo SaliSalvia/SalviaCoTrader
```

```bash
gh release view v2.3.0 --repo SaliSalvia/SalviaCoTrader
```

دانلود APK از Release (Termux، یک خط):

```bash
gh release download v2.3.0 --repo SaliSalvia/SalviaCoTrader -p "SalviaCoTrader-*.apk" -p "iniki-vase-baba-release.apk" -p "SHA256SUMS.txt" && sha256sum -c SHA256SUMS.txt
```

### ج) بیلد آزمایشی بدون انتشار

از GitHub → Actions → «Build & Release Android APK» → Run workflow روی `main` (فقط artifact می‌سازد و Release منتشر نمی‌کند)، یا محلی:

```bash
python3 scripts/check_versions.py && ./gradlew :app:assembleDebug --no-daemon
```

---

## ۳) رفتار workflow در حالت‌های مختلف

| وضعیت | نتیجه |
| --- | --- |
| Pull Request بدون Secret | تست‌ها اجرا و سبز می‌شوند؛ بیلد امضاشده با پیام notice رد می‌شود |
| Pull Request با Secretهای موجود | تست + بیلد امضاشده به‌عنوان artifact (بدون انتشار Release) |
| push روی `main` بدون Secret | خطای واضح (قرمز) با فهرست Secretهای جاافتاده |
| push روی `main` با Secretها | تست + بیلد امضاشده + artifact (بدون Release) |
| tag `v*` با Secretها | تست + بیلد + تأیید امضا/متادیتا + انتشار GitHub Release |
| tag `v*` که با `versionName` نخواند | job تست قبل از بیلد fail می‌شود |
| `API_BASE_URL` غیر https یا placeholder | job بیلد قبل از Gradle fail می‌شود |
| رمز keystore/alias غلط | `keytool` قبل از Gradle خطای واضح می‌دهد |
| APK امضانشده یا نسخه/پکیج ناهماهنگ | `apksigner`/`aapt` بیلد را fail می‌کنند |

---

## ۴) اگر Release خراب بود

- tag و شمارهٔ نسخه را دوباره استفاده نکنید؛ نسخهٔ اصلاحی با `versionCode` و `versionName` بالاتر (مثلاً `2.3.1` / `versionCode=4`) بسازید.
- اگر لازم است Release قبلی از GitHub برداشته شود (فقط با درخواست خودتان): `gh release delete v2.3.0 --repo SaliSalvia/SalviaCoTrader --yes`.
- به‌روزرسانی بک‌اند از طریق Runflare خودکار است؛ اگر دیپلوی خراب بود، در پنل Runflare نسخهٔ قبلی را برگردانید یا commit اصلاحی روی `main` بزنید و workflow پس از دیپلوی را دوباره اجرا کنید.

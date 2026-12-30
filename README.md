# دنتيست | کلینیک دندانپزشکی دنتيست

یک API بک‌اند برای رزرو نوبت آنلاین کلینیک دندانپزشکی است. کاربر عادی کلینیک‌های تأییدشده را می‌بیند، خدمات و زمان‌های آزاد را مشاهده می‌کند و نوبت رزرو می‌کند. مالک کلینیک، اطلاعات کلینیک، خدمات، ساعات کاری، تعطیلات و نوبت‌های خود را مدیریت می‌کند. ادمین بر کل سامانه نظارت دارد.

خروجی اصلی پروژه API و Swagger است.

> **یادداشت:** این پروژه با نام پروژه Compose یعنی `dental-clinic-appointment-booking-system`، پایگاه داده `dental` و پورت میزبان `8001` اجرا می‌شود؛ بنابراین می‌تواند در کنار پروژه دیگری که روی پورت `8000` است هم‌زمان کار کند.

> **یادداشت نسخه قدیمی:** مستندات نسخه قدیمی بک‌اند (promptها، گزارش‌ها و بازبینی‌ها) در پوشه `docs/legacy/` نگهداری می‌شوند.

## ۲. امکانات اصلی و نقش‌های کاربری

- احراز هویت با JWT (access/refresh) و خروج با blacklist
- سه نقش: کاربر عادی (Customer)، مالک (Owner)، ادمین (Admin)
- مدیریت کلینیک‌ها، دسته‌بندی‌ها، خدمات
- ساعات کاری هفتگی، روزهای تعطیل، بازه‌های مسدود
- محاسبه زمان‌های آزاد بر اساس تاریخ شمسی
- رزرو با قفل Redis و قید یکتای دیتابیس (جلوگیری از هم‌زمانی)
- پرداخت شبیه‌سازی‌شده، تایید، رد، لغو، تکمیل، عدم حضور
- ایمیل تأیید، یادآوری و تغییر وضعیت با Celery
- لغو خودکار نوبت‌های پرداخت‌نشده با Celery Beat
- مستندات OpenAPI/Swagger فارسی در `/api/docs/`
- پنل ادمین Django و APIهای مدیریتی ادمین

## ۳. تکنولوژی‌های استفاده‌شده

- Python 3.12، Django 5.2، Django REST Framework
- PostgreSQL 16، Redis 7
- Celery 5 و django-celery-beat
- djangorestframework-simplejwt، drf-spectacular
- django-filter، django-redis، jdatetime
- Gunicorn (سرور WSGI)، Nginx (reverse proxy)، Django test runner و unittest (کتابخانه استاندارد)، fakeredis، Docker/Docker Compose

## ۴. پیش‌نیازها

- Docker و Docker Compose نصب‌شده

## ۵. ساختار پوشه‌ها

```
config/                  # settings, urls, celery, wsgi
apps/
  accounts/              # کاربر سفارشی، JWT، نقش‌ها، پروفایل
  common/                # jalali.py (تبدیل تاریخ)، messages.py (پیام‌های فارسی)
  businesses/            # Category, Business
  services/              # Service
  scheduling/            # WorkingHour, DayOff, BlockedTime
  appointments/          # Appointment, services.py, locks.py, tasks.py
frontend/                # فرانت‌اند Next.js (App Router)
nginx/                   # پیکربندی Nginx (reverse proxy)
tests/                   # تست‌ها
requirements.txt
Dockerfile
docker-compose.yml
.env.example
manage.py
README.md
```

## ۶. متغیرهای محیطی و ساخت فایل `.env`

فایل `.env` را از `.env.example` بسازید:

```bash
cp .env.example .env
```

متغیرهای مهم:

- `DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS`
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`
- `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `REDIS_CACHE_URL`, `REDIS_LOCK_URL`
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`

## ۷. نصب و اجرا

با Docker Compose:

```bash
docker compose up --build -d
```

سرویس `backend` با Gunicorn اجرا می‌شود (نه `runserver`). سرویس `nginx` به‌عنوان reverse proxy روی پورت `8080` قرار دارد و `/static/` و `/media/` را خودش سرو می‌کند. برای پر شدن فایل‌های استاتیک یک بار این دستور را اجرا کنید:

```bash
docker compose exec -T backend python manage.py collectstatic --noinput
```

آدرس‌ها:

- API از طریق Nginx: `http://localhost:8080/api/v1/`
- Swagger از طریق Nginx: `http://localhost:8080/api/docs/`
- دسترسی مستقیم به backend: `http://localhost:8001/`

بدون Docker (محیط محلی):

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# PostgreSQL و Redis را جداگانه اجرا کنید و متغیرها را تنظیم کنید
python manage.py migrate
python manage.py runserver
```

## ۷.۱. اجرای فرانت‌اند Next.js

فرانت‌اند در پوشه `frontend/` قرار دارد و با REST API روی پورت `8001` کار می‌کند.

```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
npm run build
```

سپس `http://localhost:3000` را باز کنید. متغیر `NEXT_PUBLIC_API_URL` آدرس API است
(پیش‌فرض `http://localhost:8001/api/v1`). برای اجرا با Docker وقتی Node نصب نیست:

```bash
docker run --rm -p 3000:3000 -v "$(pwd):/app" -w /app node:20-alpine \
  sh -c "npm install && npm run dev -- -H 0.0.0.0"
```

## ۸. اجرای migration و ساخت superuser

```bash
docker compose exec -T backend python manage.py migrate --noinput
docker compose exec -T backend python manage.py createsuperuser
```

## ۸.۱. داده‌های نمونه و حساب‌های دمو

پس از migration، داده‌های نمونه را با این دستورها بارگذاری کنید:

```bash
docker compose exec -T backend python manage.py seed_clinic
docker compose exec -T backend python manage.py seed_demo_data
```

حساب‌های دمو ایجادشده توسط `seed_clinic`:

- ادمین/مالک: `admin@dentist.local` / `Admin@12345`
- دندانپزشک (مالک کلینیک): `dentist@dentist.local` / `Dentist@12345`

`seed_demo_data` دوازده بیمار دمو با گذرواژه `Patient@12345` و چهل نوبت نمونه می‌سازد.

## ۹. Swagger و JWT

Swagger UI: `http://localhost:8001/api/docs/`

Schema: `http://localhost:8001/api/schema/` (YAML پیش‌فرض، JSON با `?format=json`)

ReDoc: `http://localhost:8001/api/redoc/`

دریافت توکن:

```bash
curl -X POST http://localhost:8001/api/v1/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"pass12345"}'
```

در Swagger روی Authorize کلیک کنید و مقدار `Bearer <access>` را وارد کنید.

## ۱۰. Redis (قفل رزرو و کش)

Redis در سه DB جدا استفاده می‌شود:

- DB 1: بروکر و نتایج Celery (`CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`)
- DB 2: کش Django (`REDIS_CACHE_URL`) برای فهرست‌ها و زمان‌های آزاد
- DB 3: قفل هم‌زمانی رزرو (`REDIS_LOCK_URL`)

کلیدهای کش:

- `businesses:list`
- `services:list:{business_id}`
- `slots:{service_id}:{gregorian_date}`

قفل رزرو: `lock:appointment:{service_id}:{start_time_utc_iso}` با `SET ... NX EX 10` و آزادسازی با token compare-and-delete (Lua با fallback).

## ۱۱. Celery (تسک‌ها و زمان‌بندی Beat) و smtp4dev

تسک‌های Celery:

- `send_booking_confirmation_email`: ایمیل تأیید رزرو
- `send_status_change_email`: ایمیل تغییر وضعیت
- `send_appointment_reminder`: یادآوری ۲۴ ساعت قبل
- `cancel_unpaid_appointment`: لغو خودکار نوبت‌های پرداخت‌نشده

زمان‌بندی Beat: تسک `cancel_unpaid_appointment` هر ۱ دقیقه اجرا می‌شود (از طریق django-celery-beat، قابل تغییر از پنل ادمین).

ایمیل‌ها در smtp4dev قابل مشاهده هستند:

- رابط وب: `http://localhost:5001`
- SMTP: پورت `25` فقط داخل شبکه Docker است و روی میزبان منتشر نمی‌شود.

## ۱۲. APIهای مهم (نمونه curl)

ثبت‌نام:

```bash
curl -X POST http://localhost:8001/api/v1/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"pass12345","full_name":"User"}'
```

فهرست کلینیک‌های تأییدشده:

```bash
curl http://localhost:8001/api/v1/businesses/
```

زمان‌های آزاد:

```bash
curl "http://localhost:8001/api/v1/services/1/slots/?date=1405-10-01"
```

رزرو نوبت:

```bash
curl -X POST http://localhost:8001/api/v1/appointments/ \
  -H "Authorization: Bearer <access>" \
  -H "Content-Type: application/json" \
  -d '{"service":1,"start_time":"2026-12-22T09:00:00+03:30"}'
```

پرداخت:

```bash
curl -X POST http://localhost:8001/api/v1/appointments/1/pay/ \
  -H "Authorization: Bearer <access>"
```

لغو:

```bash
curl -X POST http://localhost:8001/api/v1/appointments/1/cancel/ \
  -H "Authorization: Bearer <access>" \
  -H "Content-Type: application/json" \
  -d '{"cancel_reason":"busy"}'
```

گزارش ادمین:

```bash
curl http://localhost:8001/api/v1/admin/stats/ \
  -H "Authorization: Bearer <admin_access>"
```

## ۱۳. اجرای تست‌ها

```bash
docker compose exec -T backend python manage.py test -v 2 --noinput
```

Django در هر اجرا یک پایگاه داده تست تازه می‌سازد. تست‌ها PostgreSQL را از طریق Docker Compose استفاده می‌کنند، برای Redis از fakeredis و برای ایمیل از backend locmem استفاده می‌شود. قبل از اجرای تست، کانتینر backend باید در حال اجرا باشد و migrationها اعمال شده باشند.

## ۱۴. زبان، تقویم شمسی و منطقه زمانی

- زبان پیام‌های API فارسی است و در `apps/common/messages.py` نگه داشته می‌شود.
- کد، نام‌ها، کامنت‌ها و تست‌ها انگلیسی هستند.
- `LANGUAGE_CODE = "fa"`، `TIME_ZONE = "Asia/Tehran"`، `USE_TZ = True`.
- `jdatetime` فقط در `apps/common/jalali.py` import می‌شود.
- دیتابیس و منطق داخلی همیشه میلادی (UTC) هستند؛ شمسی فقط در مرز API است.
- ورودی تاریخ روز به شکل شمسی `YYYY-MM-DD` (مثلا `1405-10-01`).
- خروجی نوبت شامل `start_time`/`end_time` با offset `+03:30` و فیلدهای `start_time_jalali`, `end_time_jalali`, `date_jalali` است.
- `weekday` در `WorkingHour` بر اساس هفته ایرانی است (۰=شنبه ... ۶=جمعه).

## ۱۵. متوقف کردن سرویس‌ها و عیب‌یابی

متوقف کردن:

```bash
docker compose down
```

حذف volumeها (شروع تازه):

```bash
docker compose down -v
```

نکات عیب‌یابی:

- اگر migration خطا داد، `docker compose exec -T backend python manage.py migrate --noinput` را دوباره اجرا کنید.
- اگر کش مشکل داشت، Redis را پاک کنید یا کانتینر را ریستارت کنید.
- ایمیل‌ها در `http://localhost:5001` دیده می‌شوند.
- بررسی سلامت سرویس‌ها: `docker compose ps`.

## ۱۶. محدودیت‌ها و کارهای آینده

- درگاه پرداخت واقعی ندارد (پرداخت شبیه‌سازی‌شده).
- پیامک و اعلان درون‌سامانه‌ای ندارد.
- فقط منطقه زمانی ایران پشتیبانی می‌شود.
- اپ موبایل ندارد؛ فرانت‌اند وب با Next.js در پوشه `frontend/` است.
- گزارش‌های تحلیلی پیشرفته، چند کلینیک، رزرو گروهی و کد تخفیف در نسخه اول نیستند.

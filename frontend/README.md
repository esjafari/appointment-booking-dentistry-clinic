# دنتيست — فرانت‌اند Next.js

فرانت‌اند کلینیک دندانپزشکی دنتيست با Next.js (App Router) و TypeScript.
این برنامه با REST API پروژه Django (روی پورت `8001`) کار می‌کند.

## پیش‌نیازها

- Node.js 20 یا بالاتر، یا Docker

## متغیر محیطی

فایل `.env.local` را از `.env.local.example` بسازید:

```bash
cp .env.local.example .env.local
```

`NEXT_PUBLIC_API_URL` آدرس پایه API است (پیش‌فرض: `http://localhost:8001/api/v1`).

## اجرا در حالت توسعه

```bash
npm install
npm run dev
```

سپس `http://localhost:3000` را باز کنید. بک‌اند باید روی `http://localhost:8001` در حال اجرا باشد.

اجرا با Docker (وقتی Node روی سیستم نصب نیست):

```bash
docker run --rm -p 3000:3000 -v "$(pwd):/app" -w /app node:20-alpine \
  sh -c "npm install && npm run dev -- -H 0.0.0.0"
```

## ساخت نسخه تولید

```bash
npm run build
npm run start
```

## صفحه‌ها

| مسیر | توضیح |
|---|---|
| `/` | صفحه اصلی، معرفی کلینیک، خدمات و ساعات کاری |
| `/services` | فهرست خدمات با فیلتر دسته‌بندی |
| `/services/[id]` | جزئیات خدمت، انتخاب روز شمسی و زمان آزاد و رزرو |
| `/login` | ورود با ایمیل و رمز عبور (JWT) |
| `/register` | ثبت‌نام کاربر جدید |
| `/appointments` | فهرست نوبت‌های کاربر |
| `/appointments/[id]` | جزئیات نوبت، پرداخت و لغو |
| `/panel` | پنل کلینیک برای مالک و ادمین |

## احراز هویت

ورود با JWT انجام می‌شود. توکن‌ها در `localStorage` نگهداری می‌شوند و در صورت
انقضا، توکن دسترسی با توکن تازه‌سازی خودکار تمدید می‌شود.

# پوزکالا — نسخه بازسازی شده

فروشگاه فارسی RTL با Flask و SQLAlchemy، مناسب شروع استقرار روی Render.

## امکانات موجود
- فروشگاه، جستجو، دسته‌بندی، صفحه محصول
- ثبت‌نام/ورود با رمز هش‌شده
- سبد خرید، ثبت سفارش (پرداخت آنلاین متصل نیست)
- علاقه‌مندی‌ها، آدرس و سابقه سفارش
- پنل مدیریت ساده: محصول و تغییر وضعیت سفارش
- Sitemap و robots
- PostgreSQL از طریق DATABASE_URL و SQLite محلی
- ایجاد جدول‌ها در شروع برنامه (create_all برای bootstrap؛ برای تغییرات schema در نسخه‌های بعدی migration لازم است)

## اجرا محلی
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
flask --app app init-db
flask --app app create-admin
flask --app app run
```
متغیرهای `ADMIN_EMAIL` و `ADMIN_PASSWORD` را قبل از دستور create-admin تنظیم کنید.

## استقرار
- دیتابیس PostgreSQL بسازید و `DATABASE_URL` را در Environment سرویس قرار دهید.
- `SECRET_KEY` را تنظیم کنید (Render می‌تواند مقدار generate کند).
- برای ایجاد مدیر: اجرای دستور `flask --app app create-admin` در Shell سرویس با `ADMIN_EMAIL` و `ADMIN_PASSWORD` امن.
- برای جلوگیری از استفاده غیرمجاز، رمز مدیر را در مخزن Git قرار ندهید.

## محدودیت‌های مهم
این پروژه هنوز برای فروش واقعی تأیید امنیتی نشده است: CSRF و rate-limit، migration مدیریت schema، پرداخت واقعی و callback، ذخیره‌سازی پایدار فایل/تصویر، تست جامع، OTP و بازیابی رمز باید قبل از فروش تکمیل و بررسی شوند. پرداخت آنلاین وجود ندارد.

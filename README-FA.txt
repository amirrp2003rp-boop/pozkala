پنل خصوصی مدیر پوزکالا (نمونه مستقل)

این پروژه هنوز به فروشگاه اصلی متصل نیست؛ برای اتصال، باید routes و مدل‌های app اصلی ادغام و آزمایش شوند.

راه‌اندازی محلی:
1) Python نصب باشد.
2) در پوشه پروژه اجرا کنید: pip install -r requirements.txt
3) در Windows (CMD):
   set ADMIN_USERNAME=نام_مدیر
   set ADMIN_PASSWORD=یک_رمز_قوی_و_خصوصی
   set SECRET_KEY=یک_کلید_تصادفی_طولانی
   python app.py
4) در مرورگر: http://127.0.0.1:5000/login

در Render:
- Build: pip install -r requirements.txt
- Start: gunicorn app:app
- Environment variables: ADMIN_USERNAME، ADMIN_PASSWORD_HASH (هش Werkzeug)، SECRET_KEY
- برای ایجاد هش رمز، محلی اجرا کنید: python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('رمز'))"

این پنل از محصولات و سفارش‌های آزمایشی در SQLite استفاده می‌کند. قبل از استفاده واقعی، باید با دیتابیس پایدار، CSRF، محدودسازی ورود، HTTPS، پشتیبان‌گیری و مدل سفارش/محصول فروشگاه اصلی ادغام و امنیت‌سنجی شود. رمز ساده ADMIN_PASSWORD را روی هاست عمومی استفاده نکنید؛ در Render فقط ADMIN_PASSWORD_HASH و SECRET_KEY امن تنظیم شود.

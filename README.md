# Pozkala
Flask shop base: storefront, login/registration, cart, checkout flow (manual payment coordination), customer orders, private admin role, product management by adding/deactivating, order status, sitemap/robots.

Quick start: install requirements, set SECRET_KEY, run `python app.py`. Bootstrap admin after registering: `python -c "from app import app,db,User; app.app_context().push(); u=User.query.filter_by(email='YOUR_EMAIL').first(); u.is_admin=True; db.session.commit()"`. Then sign in and visit `/manage-panel`.

Deploy: persistent PostgreSQL, environment DATABASE_URL, SECRET_KEY, COOKIE_SECURE=1 behind HTTPS; start `gunicorn app:app`. Verify deploy and backup DB first. This code has not undergone end-to-end/security validation; payment gateway, image upload/storage, product edit UI, rate limiting, password reset/email verification, concurrency-safe stock and full deployment tests remain before a production launch.

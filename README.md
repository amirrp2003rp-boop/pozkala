# Pozkala — فروشگاه مستقل (پایه Django + React)

این پروژه از ابتدا با معماری API محور طراحی شده و کدهای اختصاصی/مالکیتی فروشگاه‌های دیگر را کپی نمی‌کند.

## Backend
- Django + Django REST Framework
- PostgreSQL (Render)
- Models for category/product/order/address/cart/favorites
- Django admin
- API endpoints, serializers and permissions
- Initial migration/bootstrap via `manage.py migrate`

## Run backend locally
```bash
cd backend
python -m venv .venv
source .venv/bin/activate # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Frontend and backend are separate deployable services; frontend branding is Pozkala.

## Important
This foundation is not certified for production sales until gateway, email/OTP, CSRF/CORS configuration, deployment secrets, image storage, and functional/security tests are completed.

# Pozkala store starter

Flask RTL single-seller store, cart, checkout flow (SIMULATED sandbox only), and admin dashboard.

## Run locally

```bash
python -m venv .venv
# activate it, then
pip install -r requirements.txt
echo 'Set ADMIN_USERNAME and ADMIN_PASSWORD in your environment before running.'
python app.py
```

Set `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and `SECRET_KEY` securely. Do not use the default username/password in a public deployment. The sandbox payment screen is simulated and does NOT transfer money or connect to a real payment provider. Real payments require provider credentials and integration/verification.

## Deploy
Use Render with the included render.yaml. Configure a persistent disk at `/var/data`, and set a strong `ADMIN_PASSWORD`. Persistent disks may require a paid plan. Set `HTTPS_ONLY=1` after HTTPS is enabled. Never publish API secrets in client-side code.

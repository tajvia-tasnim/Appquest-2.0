# QueStudy: Django + PostgreSQL auth backend

Your `index.html` and `style.css` are unchanged. `script.js` changed only in the
register / login / logout / unsubscribe handlers (they now call the API) and one startup line.

## Run it (development)
```bash
# 1. PostgreSQL (once)
sudo -u postgres psql -c "CREATE USER questudy WITH PASSWORD 'questudy';"
sudo -u postgres psql -c "CREATE DATABASE questudy OWNER questudy;"

# 2. Python
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # edit DB_PASSWORD etc.

# 3. Database tables
python manage.py makemigrations accounts
python manage.py migrate
python manage.py createsuperuser                         # phone, email, name, password (for /admin)

# 4. Go
python manage.py runserver
```
Open http://127.0.0.1:8000. With `SMS_MODE=console` the OTP is printed in the terminal running
`runserver`. Set `DEV_FIXED_OTP=123456` in `.env` to keep the old demo code.

Run the tests (they use a temporary test database):  `python manage.py test`

## API (all JSON, POST needs the CSRF header, which script.js already sends)
| Endpoint | Body | Result |
|---|---|---|
| `POST /api/auth/register/start/` | name, email, phone | sends OTP |
| `POST /api/auth/register/verify/` | phone, otp | `{token}` |
| `POST /api/auth/register/complete/` | token, password | creates user, logs in, `{user}` |
| `POST /api/auth/login/` | phone, password | `{user}` |
| `POST /api/auth/logout/` | | `{ok}` |
| `GET  /api/auth/me/` | | `{user}` or `{user:null}` |
| `POST /api/auth/unsubscribe/` | | `{user}` |

## Production checklist
- `DEBUG=0`, a real `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS=https://yourdomain`.
- HTTPS (cookies become Secure automatically). Run `gunicorn config.wsgi` behind nginx; let nginx serve `frontend/`.
- Use Redis (or DatabaseCache) for `CACHES`, because the default cache is per-process and the rate limits would be per-worker.
- Fill in `accounts/sms.py` for your SMS gateway; leave `DEV_FIXED_OTP` empty.
- Billing: `accounts/services.py -> activate_subscription()` is where the Banglalink ৳1/day charge must be confirmed.
- Cron: `python manage.py purge_pending` daily.

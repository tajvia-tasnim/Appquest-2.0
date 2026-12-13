# QueStudy

Django + PostgreSQL backend, plain HTML/CSS/JS frontend (served by Django).

## Run it on your computer
```bash
# 1. PostgreSQL (once)
sudo -u postgres psql -c "CREATE USER questudy WITH PASSWORD 'questudy';"
sudo -u postgres psql -c "CREATE DATABASE questudy OWNER questudy;"
#    (Windows: create the same user and database in pgAdmin)

# 2. Python
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # then edit DB_PASSWORD if needed

# 3. University tables and data, THEN Django's own tables (this order matters)
psql -h 127.0.0.1 -U questudy -d questudy -f sql_files/01_tables.sql
psql -h 127.0.0.1 -U questudy -d questudy -f sql_files/02_data.sql
python manage.py migrate
python manage.py createsuperuser                         # email + password, for /admin

# 4. Go
python manage.py runserver
```
Open http://127.0.0.1:8000. With `APPLINK_MODE=console` the sign-up and subscribe codes are printed
in the terminal running `runserver`; `DEV_FIXED_OTP=123456` makes them all 123456.

Tests (they use a temporary database): `python manage.py test`

## Study groups (app `studygroups`)
- Stored in PostgreSQL: profiles, groups, members, **chat messages (kept forever)**.
- Stored in the cache only: cheers and rate-limit counters. They reset when the server restarts.
- PDFs shared in a group go to `media/group_resources/` (not in git). Back this folder up in production.
- Admission results: edit `data/results.json`, then run `python manage.py check_results`.

## Before putting it online
`DEBUG=0`, a real `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS=https://yourdomain`, HTTPS,
`APPLINK_MODE=live` with the real Applink keys, `REDIS_URL` (needed with more than 1 gunicorn worker),
nginx `client_max_body_size 21m`, `python manage.py collectstatic` and serve `/static/` from nginx,
keep `media/` on a persistent disk, run `python manage.py purge_pending` and `send_reminders` daily.

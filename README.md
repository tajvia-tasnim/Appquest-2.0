# QueStudy

Admission season in Bangladesh means checking one university website after another and hoping you don't miss a deadline. We made QueStudy so you can find all of that in one place.

Enter your results and it shows which public universities you can apply to, along with application dates, exam dates, fees, exam centres and application links. Checking eligibility and admission information is free, and you also get a few free sessions on the study timer.

With a subscription, you can use the timer without limits, join study groups with group chat, compete on leaderboards, read about scholarships and get SMS reminders before deadlines.

We are a team of four students from CUET, and we built this for App Quest 2.0. It's live at http://74.225.172.170

It runs on Django and PostgreSQL with plain HTML, CSS and JavaScript, and uses Banglalink Applink for SMS and subscriptions.

## How to run it

You'll need Python and PostgreSQL. First, create a database named `questudy` with a user of the same name (pgAdmin works fine). Then run:

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env           # add your database password here

psql -h 127.0.0.1 -U questudy -d questudy -f sql_files/01_tables.sql
psql -h 127.0.0.1 -U questudy -d questudy -f sql_files/02_data.sql
python manage.py migrate
python manage.py runserver
```

Load the two SQL files before `migrate`, then open http://127.0.0.1:8000.

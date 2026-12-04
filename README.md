# OTELSYS - Hotel Management System

OTELSYS is a hotel Property Management System. The existing Tkinter desktop app (`otelsys.py`) is kept intact; this repository now also includes the first Django web milestone for room operations and reservations.

## Django web app

The web app provides a responsive room dashboard, reservation list/create/detail pages, and authenticated check-in/check-out actions. Hovering over or focusing a room with a current reservation shows its available details; right-clicking a room (or pressing Shift+F10 / the context-menu key when focused) opens its action menu. Walk-in opens a new reservation; check-in shows a guest form for each person and requires at least one completed guest per room, with others entered together or added later. Nationality is selected by country code (TC for Türkiye); Turkish guests must provide their Turkish identity number. Residence address, birthplace, and registry details are optional. Group check-in accepts manually selected reservations in different rooms, validates every room and saves the whole group together. Oda Bakım tracks Temiz, Kirli, and DND status for the existing rooms; all current rooms start Kirli on first deployment, new rooms also default to Kirli, and bulk "Tümü Temiz" preserves DND rooms. It uses Django authentication; operational pages require a signed-in staff account. The first migration seeds the 53 room numbers and room types currently present in the desktop app. No desktop database or guest records are imported.

The workspace navigation is a draft: Oda Planı, Rezervasyon, Oda Bakım and Kasa link to screens, while the other entries are disabled until their behavior is implemented. Screen links open in new browser tabs, keeping the previous screen open; form submission, cancellation and refresh remain in the current tab. Refresh an existing tab to see changes made in another tab. Oda payments can be recorded against a reservation in TL, USD, EUR, GBP, CHF, AUD or CAD, with foreign-currency TL equivalents calculated using the TCMB daily ForexBuying rate, a payment method and optional discount; the rate and bulletin date are saved with each payment. When TCMB has not published a newer rate or is temporarily unavailable, the most recently fetched rate is used for up to seven days and its original bulletin date is shown. Saved payments appear in the dated Kasa ledger with currency totals and TL equivalents. The room action menu shows the planned options; unavailable actions are disabled, while existing actions remain available according to the room's reservation status. Rooms marked DND appear orange and dirty rooms appear red on Oda Planı regardless of reservation status; their existing reservation details and actions remain available. Dirty rooms also appear red with white text in Oda Bakım.

### Run locally

Requires Python 3.10+.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/` and sign in with the superuser created above. Local runs use SQLite (`db.sqlite3`).

### Supabase PostgreSQL

Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS`, and `DATABASE_URL` in the deployment environment. `DATABASE_URL` should be the Supabase PostgreSQL connection URI with SSL enabled (for example, `?sslmode=require`). Then run `python manage.py migrate` and serve with a production WSGI/ASGI server. See `.env.example` for variable names; never commit live credentials.

### Deploy to Render

The `render.yaml` Blueprint deploys the current Django branch as a web service using the Supabase database URL. In Render, choose **New → Blueprint**, connect this GitHub repository, and select `azmiulas-django-web-migration`. When prompted, enter the Supabase `DATABASE_URL` and a strong initial administrator username, email, and password. These values are stored as Render environment secrets; do not put them in Git or chat. Render generates `DJANGO_SECRET_KEY` automatically.

The first service start applies database migrations and creates the initial administrator. After the first successful deploy, remove the three `DJANGO_BOOTSTRAP_ADMIN_*` values from the service environment; the administrator account remains in the database. Render's free web service may spin down after inactivity, so the first visit can take longer. The deployed operations pages still require login.

### Tests

```powershell
python manage.py test
```

## Migration scope

The desktop app remains runnable with `python otelsys.py`. The web milestone covers room status, housekeeping, reservation create/list/detail, guest entry at check-in, check-out, and reservation-linked payments reflected in the daily cash ledger. Posting charges, broader guest management, invoices, and night audit remain follow-up migration work.

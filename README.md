# EcoTrack – Smart Waste Management and Recycling Platform

A modular Flask academic project for citizen waste reporting, collection requests, recycling awareness and administrator operations. It uses SQLite by default so it can be demonstrated locally without a database server. The schema can also be adapted to MySQL.

## Features

- Citizen registration, login, logout and editable profile; Werkzeug password hashing and Flask session authentication.
- Role-based user/admin routes. Public registration always creates a citizen account; create the first administrator using the demo seed command or promote an account from the admin dashboard.
- Waste complaints with category, location, description, optional image upload and status tracking.
- Collection requests with future-date validation, administrator assignment and status updates.
- User and administrator dashboards with live database counts, complaint tables and Chart.js visualisations.
- Leaflet/OpenStreetMap map in the admin dashboard. Location strings are geocoded through the public Nominatim service when the admin map loads; this is best-effort, approximate and subject to Nominatim usage limits. For a production system, store verified latitude/longitude and use a compliant geocoding provider.
- Recycling education pages, responsive Bootstrap layout, CSRF protection, file type/size checks and parameterised SQL.

## Folder structure

```text
ecotrack/
├── app.py
├── schema.sql
├── requirements.txt
├── .env.example
├── README.md
├── instance/                 # generated SQLite database (not committed)
├── static/
│   ├── css/style.css
│   ├── js/app.js
│   └── uploads/              # uploaded complaint images
└── templates/
    ├── base.html
    ├── home.html
    ├── auth.html
    ├── report.html
    ├── collections.html
    ├── dashboard.html
    ├── admin.html
    ├── profile.html
    └── recycling.html
```

## Run locally (Windows PowerShell)

1. Install Python 3.10 or newer.
2. Extract the project ZIP and open a terminal in the `ecotrack` folder.
3. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

4. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

5. Copy `.env.example` to `.env`. Set `SECRET_KEY` to a long random secret for any shared deployment. The app loads `.env` automatically using `python-dotenv`. For a quick local demo, the development fallback key works but must not be used in production.
6. Initialise and seed demonstration data:

   ```powershell
   flask --app app init-db
   flask --app app seed-demo
   ```

7. Start the development server:

   ```powershell
   flask --app app run --debug
   ```

8. Visit http://127.0.0.1:5000.

### Demo credentials

| Role | Email | Password |
|---|---|---|
| Administrator | `admin@ecotrack.local` | `Admin@12345` |
| Citizen | `citizen@ecotrack.local` | `Citizen@12345` |

Change or remove demo credentials before public deployment. Do not use demo passwords for real accounts.

## Database

`schema.sql` creates `users`, `waste_categories`, `waste_complaints`, `collection_requests` and `collection_assignments`, including foreign keys, status constraints and indexes. SQLite database is created at `instance/ecotrack.db`. Set `DATABASE_PATH` to change it. For MySQL, port the schema types and replace the SQLite connection helper with a MySQL driver/connection pool; the included app is configured and tested for SQLite.

## Deployment notes

### Render (free-tier availability varies)

1. Push the project to a Git repository.
2. Create a Render **Web Service** from the repository.
3. Build command: `pip install -r requirements.txt`.
4. Start command: `gunicorn app:app`.
5. Set `SECRET_KEY` to a cryptographically random value and `FLASK_DEBUG=0`.
6. Add a persistent disk and point `DATABASE_PATH` to a file on that disk if the selected plan supports it. Without persistent storage, local SQLite data and uploaded images may be lost on redeploy/restart. For a multi-instance production deployment, use managed MySQL/PostgreSQL and object storage for images.

### PythonAnywhere

Create a web app using Flask, upload the files, install `requirements.txt` in the virtual environment, configure the WSGI entry point to import `app` from this directory, and set a persistent database/upload path. Confirm the current free-plan limits before relying on it.

### Production checklist

- Use a strong secret key and HTTPS; never commit `.env`, database files or user uploads.
- Use a managed database and object storage for persistent production data.
- Add email verification, password reset, rate limiting, audit logs and backup/retention policies before real public use.
- Restrict admin role changes to trusted operators; audit all privilege changes in a production deployment.
- Validate and moderate uploaded content; image extension checks alone are not a complete malware/content security system.
- Obtain explicit consent before publishing complaint locations or images. The demo admin map uses public geocoding and approximate location text.
- Follow local municipal rules for medical, hazardous and electronic waste.

## Main routes

- `/` home; `/register`, `/login`, `/logout`, `/profile`
- `/report` submit complaint; `/collections` request pickup; `/recycling` learning guide
- `/dashboard` citizen dashboard; `/admin` administrator dashboard
- `/api/complaints` admin-only JSON location data

## Testing

Run the smoke tests with:

```powershell
python -m unittest discover -s tests -v
```

This is an academic demonstration baseline, not a certified municipal dispatch or emergency-medical-waste system.

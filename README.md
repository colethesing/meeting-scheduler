# Meeting Scheduler — CSCI 450 Final Project

A small web app for scheduling meetings. An organizer creates a poll with proposed dates and times and shares the link. Participants enter their name and mark which times work, and everyone can see the results grid.

It runs on **Azure App Service (Linux, Python)** and stores data in **Azure Database for PostgreSQL – Flexible Server**. Locally it uses a SQLite file, so you don't need a database server to develop.

**Live app:** https://meeting-scheduler-1e57d3.azurewebsites.net

## Features

| Requirement | Where |
|---|---|
| Create a poll with title, description, and proposed dates/times | `/` → `POST /polls` |
| Open a poll through a shareable link | `/p/<poll-id>` |
| Enter a name and submit availability | `POST /p/<poll-id>/respond` (submitting again with the same name updates that answer) |
| View participants' availability | `/p/<poll-id>/results` |
| Health check (app + database) | `/healthz` |

## Project layout

```
app.py              Flask app: routes, validation, logging (App Service runs app:app with gunicorn)
db.py               Database layer: PostgreSQL when DB_HOST is set, SQLite otherwise
templates/          Jinja2 HTML templates
static/             CSS and a little JavaScript (add time rows, copy link)
tests/test_app.py   Automated tests (pytest)
requirements.txt    Python dependencies installed by App Service during deployment
.env.example        Every configuration setting the app reads (no real values)
```

## Run locally

Requires Python 3.11 or newer.

```bash
git clone <your-repo-url>
cd meeting-scheduler
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. Data is saved to `local.db` in the project folder. That file is git-ignored, and you can delete it to start fresh.

### Run the tests

```bash
pip install pytest
python -m pytest -q
```

### Use PostgreSQL locally (optional)

Set the same environment variables the app uses on Azure, then run `python app.py`:

```bash
export DB_HOST=<server>.postgres.database.azure.com
export DB_NAME=scheduler
export DB_USER=<admin-user>
export DB_PASSWORD=<password>      # never commit this
```

(Windows PowerShell: `$env:DB_HOST="..."` and so on.) Your IP address must be allowed in the server's **Networking** firewall rules.

## Configuration

The app reads all of its configuration from environment variables. On Azure they are set under **App Service → Settings → Environment variables → App settings**, and none of them are in source code.

| Variable | Purpose | Example |
|---|---|---|
| `SECRET_KEY` | Signs session cookies (flash messages) | long random string |
| `DB_HOST` | PostgreSQL server; if empty, SQLite is used | `myserver.postgres.database.azure.com` |
| `DB_NAME` | Database name | `scheduler` |
| `DB_USER` | Database user | `scheduleradmin` |
| `DB_PASSWORD` | Database password | *(secret)* |
| `DB_PORT` | Port (default 5432) | `5432` |
| `DB_SSLMODE` | TLS mode (default `require`) | `require` |
| `LOG_LEVEL` | Logging level (default `INFO`) | `INFO` |
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | Tells App Service to `pip install` during deployment | `true` |

## How data persistence works

- Polls, time slots, responses, and availability are stored in four tables in PostgreSQL (see `db.py`). That database runs outside the App Service, so restarting or redeploying the app does not touch it.
- When the app starts, it runs `CREATE TABLE IF NOT EXISTS`. That creates the tables on the first run and does nothing afterward. It never drops or deletes data.
- `tests/test_app.py::test_data_survives_restart` checks this by starting a second app instance and reading the first instance's data.

## Logging

The app logs to stdout, and App Service collects stdout in its **Log stream**. Each log line includes the app version and database backend at startup, every poll created, every availability submission, and the full error for any failure. Names and descriptions are not logged.

## Deployment

See **CSCI450_Deployment_Guide.docx** for step-by-step Azure instructions.

## Team

| Member | Contributions |
|---|---|
| Cole Thesing | Created the Flask application and tests, tested it locally, and set up the GitHub repository. Made the first Azure deployment attempt (resource group, PostgreSQL server) and documented the region-policy and App Service quota errors. Drafted the deployment guide and architecture diagram. |
| *Ryan Wetzstein* | *Deployment to Azure, Evidence, Appended troubleshooting record, and did update demonstration* |

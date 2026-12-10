"""Meeting Scheduler - CSCI 450 final project.

An organizer creates a poll with proposed times, shares the link,
participants mark their availability, and everyone can view the results.
"""
import logging
import os
import secrets
import sys
from datetime import datetime, timezone

from flask import Flask, abort, flash, redirect, render_template, request, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

import db

APP_VERSION = "1.0.0"

MAX_SLOTS = 20
MAX_NAME = 60
MAX_TITLE = 120
MAX_DESCRIPTION = 1000


def configure_logging():
    # App Service collects anything written to stdout/stderr into its log stream.
    logging.basicConfig(
        stream=sys.stdout,
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        force=True,
    )


def utcnow_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def create_app(test_config=None):
    configure_logging()
    app = Flask(__name__)
    app.config.update(
        # SECRET_KEY must be set as an App Service application setting in production.
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        SQLITE_PATH=os.environ.get("SQLITE_PATH", os.path.join(app.root_path, "local.db")),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    if not os.environ.get("SECRET_KEY"):
        app.logger.warning("SECRET_KEY is not set; using a temporary key (fine for local dev only)")

    # App Service terminates HTTPS at its front end and forwards plain HTTP.
    # ProxyFix makes Flask build https:// share links from the forwarded headers.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    app.logger.info("Meeting Scheduler v%s starting (database=%s)", APP_VERSION, db.backend())

    @app.context_processor
    def inject_globals():
        return {"app_version": APP_VERSION}

    @app.template_filter("pretty_time")
    def pretty_time(value):
        try:
            dt = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return value
        return dt.strftime("%a %b %d, %Y · %I:%M %p").replace(" 0", " ")

    # ---------- helpers ----------

    def load_poll(poll_id):
        poll = db.query("SELECT * FROM polls WHERE id = ?", (poll_id,), one=True)
        if poll is None:
            abort(404)
        slots = db.query(
            "SELECT * FROM time_slots WHERE poll_id = ? ORDER BY starts_at, id", (poll_id,)
        )
        return poll, slots

    def load_results(poll_id, slots):
        responses = db.query(
            "SELECT * FROM responses WHERE poll_id = ? ORDER BY submitted_at, id", (poll_id,)
        )
        marks = db.query(
            """SELECT a.response_id, a.slot_id FROM availability a
               JOIN responses r ON r.id = a.response_id WHERE r.poll_id = ?""",
            (poll_id,),
        )
        marked = {(m["response_id"], m["slot_id"]) for m in marks}
        counts = {s["id"]: 0 for s in slots}
        for r in responses:
            r["available"] = {s["id"] for s in slots if (r["id"], s["id"]) in marked}
            for sid in r["available"]:
                counts[sid] += 1
        return responses, counts

    # ---------- routes ----------

    @app.get("/")
    def index():
        recent = db.query("SELECT id, title, created_at FROM polls ORDER BY created_at DESC LIMIT 5")
        return render_template("index.html", recent=recent)

    @app.post("/polls")
    def create_poll():
        title = request.form.get("title", "").strip()[:MAX_TITLE]
        description = request.form.get("description", "").strip()[:MAX_DESCRIPTION]
        organizer = request.form.get("organizer", "").strip()[:MAX_NAME]
        duration = request.form.get("duration", "60")
        raw_slots = [s.strip() for s in request.form.getlist("slot") if s.strip()]

        errors = []
        if not title:
            errors.append("Please give the meeting a title.")
        try:
            duration = max(5, min(int(duration), 600))
        except ValueError:
            duration = 60
        slots = []
        for s in raw_slots:
            try:
                slots.append(datetime.fromisoformat(s).strftime("%Y-%m-%dT%H:%M"))
            except ValueError:
                errors.append(f"'{s}' isn't a valid date and time.")
        slots = sorted(set(slots))
        if not slots:
            errors.append("Add at least one proposed date and time.")
        if len(slots) > MAX_SLOTS:
            errors.append(f"Please propose no more than {MAX_SLOTS} times.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("index.html", form=request.form, slots=raw_slots, recent=[]), 400

        poll_id = secrets.token_urlsafe(6)
        try:
            db.execute(
                "INSERT INTO polls (id, title, description, organizer, created_at) VALUES (?, ?, ?, ?, ?)",
                (poll_id, title, description, organizer, utcnow_iso()),
            )
            for s in slots:
                db.execute(
                    "INSERT INTO time_slots (poll_id, starts_at, duration_minutes) VALUES (?, ?, ?)",
                    (poll_id, s, duration),
                )
            db.commit()
        except Exception:
            db.rollback()
            app.logger.exception("Failed to create poll")
            raise
        app.logger.info("Poll created id=%s slots=%d", poll_id, len(slots))
        return redirect(url_for("poll_created", poll_id=poll_id))

    @app.get("/p/<poll_id>/created")
    def poll_created(poll_id):
        poll, slots = load_poll(poll_id)
        share_url = url_for("view_poll", poll_id=poll_id, _external=True)
        return render_template("created.html", poll=poll, slots=slots, share_url=share_url)

    @app.get("/p/<poll_id>")
    def view_poll(poll_id):
        poll, slots = load_poll(poll_id)
        return render_template("poll.html", poll=poll, slots=slots)

    @app.post("/p/<poll_id>/respond")
    def respond(poll_id):
        poll, slots = load_poll(poll_id)
        name = request.form.get("name", "").strip()[:MAX_NAME]
        valid_ids = {s["id"] for s in slots}
        chosen = set()
        for v in request.form.getlist("slot"):
            if v.isdigit() and int(v) in valid_ids:
                chosen.add(int(v))

        if not name:
            flash("Please enter your name.", "error")
            return render_template("poll.html", poll=poll, slots=slots, chosen=chosen), 400

        try:
            # Same name (case-insensitive) updates the earlier response instead of duplicating it.
            existing = db.query(
                "SELECT id FROM responses WHERE poll_id = ? AND LOWER(participant_name) = LOWER(?)",
                (poll_id, name),
                one=True,
            )
            if existing:
                response_id = existing["id"]
                db.execute(
                    "UPDATE responses SET participant_name = ?, submitted_at = ? WHERE id = ?",
                    (name, utcnow_iso(), response_id),
                )
                db.execute("DELETE FROM availability WHERE response_id = ?", (response_id,))
                action = "updated"
            else:
                response_id = db.execute(
                    "INSERT INTO responses (poll_id, participant_name, submitted_at) VALUES (?, ?, ?) RETURNING id",
                    (poll_id, name, utcnow_iso()),
                )
                action = "submitted"
            for sid in chosen:
                db.execute(
                    "INSERT INTO availability (response_id, slot_id) VALUES (?, ?)", (response_id, sid)
                )
            db.commit()
        except Exception:
            db.rollback()
            app.logger.exception("Failed to save response for poll %s", poll_id)
            raise

        app.logger.info("Availability %s poll=%s slots=%d", action, poll_id, len(chosen))
        flash(f"Thanks, {name}! Your availability was {action}.", "success")
        return redirect(url_for("results", poll_id=poll_id))

    @app.get("/p/<poll_id>/results")
    def results(poll_id):
        poll, slots = load_poll(poll_id)
        responses, counts = load_results(poll_id, slots)
        share_url = url_for("view_poll", poll_id=poll_id, _external=True)
        return render_template(
            "results.html", poll=poll, slots=slots, responses=responses, counts=counts, share_url=share_url
        )

    @app.get("/healthz")
    def healthz():
        # Used for App Service health checks and for verifying the DB connection.
        try:
            db.query("SELECT 1 AS ok", one=True)
        except Exception:
            app.logger.exception("Health check failed")
            return {"status": "error", "database": db.backend()}, 503
        return {"status": "ok", "version": APP_VERSION, "database": db.backend()}

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", message="That poll doesn't exist."), 404

    @app.errorhandler(500)
    def server_error(_e):
        return render_template("error.html", message="Something went wrong on our side."), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", "5000")))

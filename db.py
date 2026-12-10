"""Database layer.

Uses Azure Database for PostgreSQL when DB_HOST is set (production on Azure),
and a local SQLite file otherwise (local development and tests).
All settings come from environment variables - no credentials in code.
"""
import logging
import os
import sqlite3

from flask import current_app, g

log = logging.getLogger(__name__)

SQLITE_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS polls (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        organizer TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS time_slots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
        starts_at TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL DEFAULT 60
    )""",
    """CREATE TABLE IF NOT EXISTS responses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
        participant_name TEXT NOT NULL,
        submitted_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS availability (
        response_id INTEGER NOT NULL REFERENCES responses(id) ON DELETE CASCADE,
        slot_id INTEGER NOT NULL REFERENCES time_slots(id) ON DELETE CASCADE,
        PRIMARY KEY (response_id, slot_id)
    )""",
]

POSTGRES_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS polls (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        organizer TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS time_slots (
        id SERIAL PRIMARY KEY,
        poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
        starts_at TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL DEFAULT 60
    )""",
    """CREATE TABLE IF NOT EXISTS responses (
        id SERIAL PRIMARY KEY,
        poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
        participant_name TEXT NOT NULL,
        submitted_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS availability (
        response_id INTEGER NOT NULL REFERENCES responses(id) ON DELETE CASCADE,
        slot_id INTEGER NOT NULL REFERENCES time_slots(id) ON DELETE CASCADE,
        PRIMARY KEY (response_id, slot_id)
    )""",
]


def backend():
    """'postgres' if DB_HOST is configured, otherwise 'sqlite'."""
    return "postgres" if os.environ.get("DB_HOST") else "sqlite"


def _connect():
    if backend() == "postgres":
        import psycopg  # imported lazily so local dev doesn't need it
        from psycopg.rows import dict_row

        return psycopg.connect(
            host=os.environ["DB_HOST"],
            dbname=os.environ.get("DB_NAME", "scheduler"),
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            port=int(os.environ.get("DB_PORT", "5432")),
            sslmode=os.environ.get("DB_SSLMODE", "require"),
            connect_timeout=10,
            row_factory=dict_row,
        )

    path = current_app.config["SQLITE_PATH"]
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def _sql(query):
    # Queries are written with '?' placeholders; psycopg uses '%s'.
    return query.replace("?", "%s") if backend() == "postgres" else query


def query(sql, params=(), one=False):
    cur = get_db().execute(_sql(sql), params)
    rows = cur.fetchall()
    rows = [dict(r) for r in rows]
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    """Run a write statement. Returns the first column of a RETURNING row, if any."""
    cur = get_db().execute(_sql(sql), params)
    if "RETURNING" in sql.upper():
        row = cur.fetchone()
        return list(dict(row).values())[0] if row else None
    return None


def commit():
    get_db().commit()


def rollback():
    get_db().rollback()


def init_db():
    """Create tables if they don't exist. Never drops or deletes data,
    so it is safe to run on every startup and every redeployment."""
    schema = POSTGRES_SCHEMA if backend() == "postgres" else SQLITE_SCHEMA
    conn = _connect()
    try:
        for stmt in schema:
            conn.execute(stmt)
        conn.commit()
    finally:
        conn.close()
    log.info("Database ready (backend=%s)", backend())


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()

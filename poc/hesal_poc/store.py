"""SQLite stands in for PostgreSQL in the PoC (production: pgvector + the 'arabic' text search
configuration, ADR 0004). Same tables and the same access filter, one file, no server."""
import json
import sqlite3
import time

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY, doc_id TEXT, title TEXT, version TEXT, kind TEXT,
  company_id TEXT, service TEXT, page INTEGER, section TEXT, tier TEXT, quality REAL,
  text TEXT, tokens TEXT, embedding BLOB, embed_model TEXT, suspicious INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, session_id TEXT, employee_id TEXT, role TEXT, content TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS summaries (
  session_id TEXT, upto_id INTEGER, content TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS statements (
  employee_id TEXT, month TEXT, summary TEXT, tier TEXT, reconciles INTEGER,
  suspicious INTEGER, created_at REAL, delete_after REAL,
  PRIMARY KEY (employee_id, month));
"""


def connect(path=None):
    config.STATE.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path or config.STATE / "hesal.db")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def reset_documents(db):
    db.execute("DELETE FROM chunks")
    db.execute("DELETE FROM meta WHERE key='embed_model'")
    db.commit()


def set_meta(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
    db.commit()


def get_meta(db, key):
    r = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else None


# ---- chat history (multi-turn, in SQL) ----
def add_message(db, session_id, employee_id, role, content):
    db.execute("INSERT INTO messages (session_id, employee_id, role, content, ts) VALUES (?,?,?,?,?)",
               (session_id, employee_id, role, content, time.time()))
    db.commit()


def messages(db, session_id, employee_id, after_id=0):
    # employee_id in the filter: a session id from another employee returns nothing.
    return db.execute("SELECT id, role, content FROM messages WHERE session_id=? AND employee_id=? AND id>? ORDER BY id",
                      (session_id, employee_id, after_id)).fetchall()


def latest_summary(db, session_id):
    return db.execute("SELECT upto_id, content FROM summaries WHERE session_id=? ORDER BY upto_id DESC LIMIT 1", (session_id,)).fetchone()


def save_summary(db, session_id, upto_id, content):
    db.execute("INSERT INTO summaries VALUES (?,?,?,?)", (session_id, upto_id, content, time.time()))
    db.commit()


# ---- statement summaries (category totals only) ----
def save_statement(db, employee_id, st):
    now = time.time()
    db.execute("INSERT OR REPLACE INTO statements VALUES (?,?,?,?,?,?,?,?)",
               (employee_id, st.month, json.dumps(st.summary(), ensure_ascii=False), st.tier, int(st.reconciles),
                int(st.suspicious_text), now, now + config.STATEMENT_RETENTION_DAYS * 86400))
    db.commit()


def latest_statement(db, employee_id):
    r = db.execute("SELECT summary FROM statements WHERE employee_id=? AND delete_after>? ORDER BY month DESC LIMIT 1",
                   (employee_id, time.time())).fetchone()
    return json.loads(r["summary"]) if r else None

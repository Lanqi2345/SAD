"""Task record store. SQLite is an explicitly local-only smoke-test substitute."""
import os, time, sqlite3, uuid
from contextlib import contextmanager

MODE = os.getenv("MODE", "b")
DSN = os.getenv("DATABASE_URL", "")
SQLITE = not DSN
MAX_ATTEMPTS = int(os.getenv("MAX_ATTEMPTS", "3"))
LEASE = float(os.getenv("LEASE_SECONDS", "12"))

@contextmanager
def connection():
    if SQLITE:
        c = sqlite3.connect(os.getenv("SQLITE_PATH", "smoke.sqlite3"), timeout=10)
        c.row_factory = sqlite3.Row
    else:
        import psycopg
        from psycopg.rows import dict_row
        c = psycopg.connect(DSN, row_factory=dict_row)
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()

def q(c, sql, args=()):
    return c.execute(sql if SQLITE else sql.replace("?", "%s"), args)

def init():
    with connection() as c:
        if not SQLITE:
            q(c,"SELECT pg_advisory_xact_lock(830303)")
        q(c, """CREATE TABLE IF NOT EXISTS tasks (
            mode TEXT NOT NULL, id TEXT NOT NULL, duration DOUBLE PRECISION NOT NULL,
            status TEXT NOT NULL, stage TEXT NOT NULL, created DOUBLE PRECISION NOT NULL,
            started DOUBLE PRECISION, finished DOUBLE PRECISION, attempts INTEGER NOT NULL DEFAULT 0,
            token TEXT, lease DOUBLE PRECISION, result TEXT, error TEXT,
            PRIMARY KEY(mode,id))""")
        q(c, "CREATE INDEX IF NOT EXISTS tasks_queue_idx ON tasks(mode,status,created)")
        q(c, """CREATE TABLE IF NOT EXISTS business_trips (
            id INTEGER PRIMARY KEY, destination TEXT NOT NULL)""")
        q(c, "INSERT INTO business_trips VALUES(1,'Shanghai') ON CONFLICT DO NOTHING")

def create(task_id, duration, rollback=False):
    with connection() as c:
        row = q(c, """INSERT INTO tasks(mode,id,duration,status,stage,created)
            VALUES(?,?,?,'pending','queued',?) ON CONFLICT DO NOTHING RETURNING id""",
            (MODE,task_id,duration,time.time())).fetchone()
        if rollback:
            raise RuntimeError("injected transaction rollback")
        return row is not None

def get(task_id):
    with connection() as c:
        row = q(c,"SELECT * FROM tasks WHERE mode=? AND id=?",(MODE,task_id)).fetchone()
        return dict(row) if row else None

def business():
    with connection() as c:
        return dict(q(c,"SELECT * FROM business_trips WHERE id=1").fetchone())

def recover_local():
    """Single API instance only: replay pending, mark running interrupted at restart."""
    with connection() as c:
        q(c,"UPDATE tasks SET status='interrupted',stage='interrupted',finished=?,error='API restarted' WHERE mode=? AND status='running'",(time.time(),MODE))
        if MODE == "a":
            q(c,"UPDATE tasks SET status='interrupted',stage='interrupted',finished=?,error='API restarted' WHERE mode=? AND status='pending'",(time.time(),MODE))
        return [r["id"] for r in q(c,"SELECT id FROM tasks WHERE mode=? AND status='pending'",(MODE,)).fetchall()]

def start(task_id):
    """Celery redelivery can supersede an abandoned attempt; fencing protects writes."""
    token = uuid.uuid4().hex
    with connection() as c:
        row = q(c,"""UPDATE tasks SET status='running',stage='starting',started=COALESCE(started,?),
            token=?,attempts=attempts+1,lease=? WHERE mode=? AND id=?
            AND status IN ('pending','running') AND attempts < ? RETURNING *""",
            (time.time(),token,time.time()+LEASE,MODE,task_id,MAX_ATTEMPTS)).fetchone()
        if not row:
            q(c,"""UPDATE tasks SET status='failed',stage='failed',finished=?,error='attempt limit'
                WHERE mode=? AND id=? AND status IN ('pending','running') AND attempts>=?""",
                (time.time(),MODE,task_id,MAX_ATTEMPTS))
        return dict(row) if row else None

def claim_pg():
    if SQLITE:
        raise RuntimeError("D requires real PostgreSQL")
    now = time.time()
    with connection() as c:
        q(c,"""UPDATE tasks SET status='failed',stage='failed',finished=?,error='lease expired / attempt limit'
            WHERE mode=? AND status='running' AND lease<? AND attempts>=?""",(now,MODE,now,MAX_ATTEMPTS))
        row = q(c,"""SELECT id FROM tasks WHERE mode=? AND
            (status='pending' OR (status='running' AND lease<?)) AND attempts<?
            ORDER BY created LIMIT 1 FOR UPDATE SKIP LOCKED""",(MODE,now,MAX_ATTEMPTS)).fetchone()
        if not row:
            return None
        # A pending task may be inserted while this worker opens its connection
        # or executes the SELECT. Timestamp execution only after acquiring it.
        claimed_at = time.time()
        result = q(c,"""UPDATE tasks SET status='running',stage='starting',started=COALESCE(started,?),
            token=?,attempts=attempts+1,lease=? WHERE mode=? AND id=? RETURNING *""",
            (claimed_at,uuid.uuid4().hex,claimed_at+LEASE,MODE,row["id"])).fetchone()
        return dict(result)

def update(task_id, token, stage):
    with connection() as c:
        return q(c,"UPDATE tasks SET stage=?,lease=? WHERE mode=? AND id=? AND token=? AND status='running'",
            (stage,time.time()+LEASE,MODE,task_id,token)).rowcount == 1

def finish(task_id, token, status, result=None, error=None):
    with connection() as c:
        return q(c,"""UPDATE tasks SET status=?,stage=?,finished=?,result=?,error=?
            WHERE mode=? AND id=? AND token=? AND status='running'""",
            (status,status,time.time(),result,error,MODE,task_id,token)).rowcount == 1

"""
SQLite storage for FaceAttend.
Zero-config, single file at data/attendance.db. Stores enrolled students
(name, roll, department, year, averaged face embedding) and attendance records.
"""
import os
import sqlite3
import datetime
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "data")
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "attendance.db")

# a student marked after this time counts as "Late"
LATE_AFTER = os.environ.get("FACEATTEND_LATE_AFTER", "09:30")


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT NOT NULL,
                roll       TEXT NOT NULL UNIQUE,
                department TEXT DEFAULT '',
                year       TEXT DEFAULT '',
                embedding  BLOB NOT NULL,
                shots      INTEGER DEFAULT 1,
                created    TEXT NOT NULL
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS attendance (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                name       TEXT NOT NULL,
                roll       TEXT NOT NULL,
                department TEXT DEFAULT '',
                ts         TEXT NOT NULL,
                day        TEXT NOT NULL,
                session    TEXT DEFAULT 'Morning',
                status     TEXT DEFAULT 'present',
                score      REAL,
                UNIQUE(roll, day)
            )""")
        # forward-compatible migrations (ignore if already present)
        for tbl, col, decl in [("students", "department", "TEXT DEFAULT ''"),
                               ("students", "year", "TEXT DEFAULT ''"),
                               ("attendance", "department", "TEXT DEFAULT ''"),
                               ("attendance", "session", "TEXT DEFAULT 'Morning'"),
                               ("attendance", "status", "TEXT DEFAULT 'present'")]:
            try:
                c.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {decl}")
            except sqlite3.OperationalError:
                pass


# ---------- students ----------
def add_student(name, roll, embedding, department="", year="", shots=1):
    emb = np.asarray(embedding, dtype=np.float32).tobytes()
    now = datetime.datetime.now().isoformat(timespec="seconds")
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO students (name, roll, department, year, embedding, shots, created) "
            "VALUES (?,?,?,?,?,?,?)", (name, roll, department, year, emb, shots, now))
        return cur.lastrowid


def roll_exists(roll):
    with _conn() as c:
        return c.execute("SELECT 1 FROM students WHERE roll=?", (roll,)).fetchone() is not None


def get_all_students():
    """Returns (list_of_meta, np.array[N,512] embeddings)."""
    with _conn() as c:
        rows = c.execute(
            "SELECT id,name,roll,department,year,embedding,shots,created FROM students "
            "ORDER BY id DESC").fetchall()
    meta, embs = [], []
    for r in rows:
        meta.append({"id": r["id"], "name": r["name"], "roll": r["roll"],
                     "department": r["department"] or "", "year": r["year"] or "",
                     "shots": r["shots"], "created": r["created"]})
        embs.append(np.frombuffer(r["embedding"], dtype=np.float32))
    mat = np.vstack(embs) if embs else np.zeros((0, 512), dtype=np.float32)
    return meta, mat


def delete_student(roll):
    with _conn() as c:
        c.execute("DELETE FROM students WHERE roll=?", (roll,))
        c.execute("DELETE FROM attendance WHERE roll=?", (roll,))


def count_students():
    with _conn() as c:
        return c.execute("SELECT COUNT(*) n FROM students").fetchone()["n"]


def list_departments():
    with _conn() as c:
        rows = c.execute("SELECT DISTINCT department FROM students "
                         "WHERE department<>'' ORDER BY department").fetchall()
    return [r["department"] for r in rows]


# ---------- attendance ----------
def _session_for(dt):
    return "Morning" if dt.hour < 12 else "Afternoon"


def _status_for(dt):
    hh, mm = LATE_AFTER.split(":")
    cutoff = dt.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
    return "late" if dt > cutoff else "present"


def mark_attendance(student_id, name, roll, score, department=""):
    now = datetime.datetime.now()
    day = now.strftime("%Y-%m-%d")
    ts = now.isoformat(timespec="seconds")
    with _conn() as c:
        existing = c.execute(
            "SELECT ts,status FROM attendance WHERE roll=? AND day=?", (roll, day)).fetchone()
        if existing:
            return {"newly_marked": False, "at": existing["ts"], "status": existing["status"]}
        st = _status_for(now)
        c.execute(
            "INSERT INTO attendance (student_id,name,roll,department,ts,day,session,status,score) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (student_id, name, roll, department, ts, day, _session_for(now), st, float(score)))
        return {"newly_marked": True, "at": ts, "status": st}


def get_attendance(day=None):
    if day is None:
        day = datetime.datetime.now().strftime("%Y-%m-%d")
    with _conn() as c:
        rows = c.execute(
            "SELECT name,roll,department,ts,day,session,status,score FROM attendance "
            "WHERE day=? ORDER BY ts DESC", (day,)).fetchall()
    return [dict(r) for r in rows]


def get_all_attendance():
    with _conn() as c:
        rows = c.execute(
            "SELECT name,roll,department,ts,day,session,status,score FROM attendance "
            "ORDER BY day DESC, ts DESC").fetchall()
    return [dict(r) for r in rows]


def today_overview():
    """Present / Late / Absent counts for today."""
    day = datetime.datetime.now().strftime("%Y-%m-%d")
    total = count_students()
    with _conn() as c:
        rows = c.execute(
            "SELECT status, COUNT(*) n FROM attendance WHERE day=? GROUP BY status",
            (day,)).fetchall()
    present = late = 0
    for r in rows:
        if r["status"] == "late":
            late = r["n"]
        else:
            present = r["n"]
    absent = max(total - present - late, 0)
    return {"present": present, "late": late, "absent": absent, "total": total}


def records_summary():
    """Aggregates for the Records page + recent session rows."""
    total = count_students()
    with _conn() as c:
        sessions = c.execute(
            "SELECT COUNT(*) n FROM (SELECT DISTINCT day,session FROM attendance)").fetchone()["n"]
        present_total = c.execute("SELECT COUNT(*) n FROM attendance").fetchone()["n"]
        rows = c.execute("""
            SELECT day, session, COALESCE(NULLIF(department,''),'General') dept,
                   COUNT(*) present
            FROM attendance GROUP BY day, session, dept
            ORDER BY day DESC, session DESC LIMIT 12""").fetchall()
        dept_tot = {r["department"] or "General": r["n"] for r in c.execute(
            "SELECT COALESCE(NULLIF(department,''),'General') department, COUNT(*) n "
            "FROM students GROUP BY department").fetchall()}

    recent = []
    for r in rows:
        dtot = dept_tot.get(r["dept"], total) or total
        recent.append({"day": r["day"], "session": r["session"], "department": r["dept"],
                       "present": r["present"], "absent": max(dtot - r["present"], 0)})
    slots = sessions * total
    absent_total = max(slots - present_total, 0)
    avg = round((present_total / slots) * 100) if slots else 0
    return {"sessions": sessions, "avg_attendance": avg,
            "present_total": present_total, "absent_total": absent_total,
            "recent": recent}


if __name__ == "__main__":
    init_db()
    print("DB initialised at", DB_PATH, "| students:", count_students())

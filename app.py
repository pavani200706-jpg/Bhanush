"""
FastAPI server for FaceAttend.
Serves the browser UI and the recognition/enrollment API, all on localhost.
Run:  uvicorn backend.app:app --host 127.0.0.1 --port 8000
"""
import os
import io
import base64
import csv
import datetime
from typing import Optional, List

import numpy as np
import cv2
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import sys
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import db
from engine import get_engine, MATCH_THRESHOLD

HERE = os.path.dirname(os.path.abspath(__file__))
FRONTEND = os.path.join(HERE, "..", "frontend")

app = FastAPI(title="FaceAttend")
ENGINE = None


@app.on_event("startup")
def _startup():
    global ENGINE
    db.init_db()
    print("[app] loading face engine (first run downloads models)...")
    ENGINE = get_engine()
    print("[app] ready. liveness:", "ON" if ENGINE.liveness_enabled else "OFF")


def decode_image(data_url_or_b64: str):
    s = data_url_or_b64
    if "," in s and s.strip().startswith("data:"):
        s = s.split(",", 1)[1]
    try:
        raw = base64.b64decode(s)
    except Exception:
        raise HTTPException(400, "bad image encoding")
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "could not decode image")
    return img


class EnrollReq(BaseModel):
    name: str
    roll: str
    department: Optional[str] = ""
    year: Optional[str] = ""
    images: List[str]


class RecognizeReq(BaseModel):
    image: str


# ---------------- API ----------------
@app.get("/api/health")
def health():
    return {"ok": True, "provider": ENGINE.provider if ENGINE else "loading",
            "liveness": bool(ENGINE and ENGINE.liveness_enabled),
            "students": db.count_students(), "threshold": MATCH_THRESHOLD}


@app.post("/api/enroll")
def enroll(req: EnrollReq):
    name, roll = req.name.strip(), req.roll.strip()
    if not name or not roll:
        raise HTTPException(400, "Name and roll number are required")
    if db.roll_exists(roll):
        raise HTTPException(409, f"Roll number '{roll}' is already enrolled")
    if not req.images:
        raise HTTPException(400, "No images captured")

    embs = []
    for img_b64 in req.images:
        img = decode_image(img_b64)
        face = ENGINE.largest_face(img)
        if face is not None:
            embs.append(face["embedding"])
    if not embs:
        raise HTTPException(422, "No face detected. Make sure the face is clear and well-lit.")

    avg = np.mean(np.vstack(embs), axis=0)
    avg = avg / (np.linalg.norm(avg) + 1e-9)
    sid = db.add_student(name, roll, avg, (req.department or "").strip(),
                         (req.year or "").strip(), shots=len(embs))
    return {"ok": True, "id": sid, "name": name, "roll": roll, "shots_used": len(embs)}


@app.post("/api/recognize")
def recognize(req: RecognizeReq):
    img = decode_image(req.image)
    face = ENGINE.largest_face(img)
    if face is None:
        return {"status": "no_face", "message": "No face detected"}

    is_real, real_prob = ENGINE.check_liveness(img, face["bbox"])
    if not is_real:
        return {"status": "spoof", "message": "Spoof detected (photo/screen)",
                "liveness": real_prob}

    meta, mat = db.get_all_students()
    student, score = ENGINE.match(face["embedding"], mat, meta)
    if student is None:
        return {"status": "unknown", "message": "Face not recognised",
                "score": round(score, 3), "liveness": real_prob}

    res = db.mark_attendance(student["id"], student["name"], student["roll"],
                             score, student.get("department", ""))
    return {"status": "recognized",
            "name": student["name"], "roll": student["roll"],
            "department": student.get("department", ""), "year": student.get("year", ""),
            "score": round(score, 3), "liveness": real_prob,
            "newly_marked": res["newly_marked"], "at": res["at"],
            "att_status": res["status"]}


@app.get("/api/students")
def students():
    meta, _ = db.get_all_students()
    return {"count": len(meta), "students": meta}


@app.delete("/api/students/{roll}")
def del_student(roll: str):
    db.delete_student(roll)
    return {"ok": True}


@app.get("/api/overview")
def overview():
    return db.today_overview()


@app.get("/api/records/summary")
def records_summary():
    return db.records_summary()


@app.get("/api/departments")
def departments():
    return {"departments": db.list_departments()}


@app.get("/api/attendance")
def attendance(day: Optional[str] = None):
    return {"day": day or datetime.datetime.now().strftime("%Y-%m-%d"),
            "records": db.get_attendance(day)}


@app.get("/api/attendance/export")
def export_csv():
    rows = db.get_all_attendance()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["name", "roll", "department", "timestamp", "day", "session", "status", "score"])
    for r in rows:
        w.writerow([r["name"], r["roll"], r.get("department", ""), r["ts"],
                    r["day"], r.get("session", ""), r.get("status", ""), r["score"]])
    buf.seek(0)
    fn = f"attendance_{datetime.datetime.now():%Y%m%d_%H%M%S}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={fn}"})


# ---------------- frontend ----------------
@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(FRONTEND, "index.html"), encoding="utf-8") as f:
        return f.read()

app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

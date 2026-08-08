# FaceAttend — AI Face Recognition Attendance System
### Final-year project reference guide

**What it is:** an offline attendance system that runs entirely on one Windows
laptop. It opens in a browser (`localhost`), uses the laptop webcam to see a
student's face, checks the face is real (not a photo), recognises who it is,
and marks them present in a local database. **No internet required after setup.**

---

## 1. The verified stack (23 Jul 2026)

| Layer | Choice | Package / source |
|---|---|---|
| Face detection | SCRFD (in InsightFace `buffalo_l`) | `insightface` |
| Face embedding | ArcFace w600k_r50 (512-d) | `insightface` |
| Inference runtime | ONNX Runtime (CPU, or DirectML for GPU) | `onnxruntime` / `onnxruntime-directml` |
| Anti-spoofing / liveness | Silent-Face-Anti-Spoofing (MiniFASNetV2) | ONNX model file (bundled in `models/`) |
| Face matching | NumPy cosine similarity (brute force) | `numpy` |
| Backend | FastAPI + Uvicorn | `fastapi`, `uvicorn` |
| Frontend | Vanilla JS `getUserMedia` + canvas | native browser API |
| Database | SQLite | `sqlite3` (Python built-in) |

> License note: InsightFace `buffalo_l` recognition models are **research /
> non-commercial** use — fine for an academic final-year project.

---

## 2. How it works (data flow)

```
   ┌─────────── Browser (localhost:8000) ───────────┐
   │  webcam ──getUserMedia──► <video> ──canvas──►  │
   │            captured JPEG frame                 │
   └───────────────────┬────────────────────────────┘
                       │  HTTP POST  /api/recognize   (base64 JPEG)
                       ▼
   ┌──────────── FastAPI backend (Python, on the laptop) ──────────┐
   │  1. decode image                                              │
   │  2. SCRFD  → find face + crop                                 │
   │  3. Silent-Face → REAL or SPOOF?   (reject photos/screens)    │
   │  4. ArcFace → 512-d embedding                                 │
   │  5. cosine match vs enrolled embeddings (NumPy)              │
   │  6. if score ≥ threshold → mark present in SQLite            │
   └───────────────────┬──────────────────────────────────────────┘
                       │  JSON: { name, roll, status, score }
                       ▼
            Browser shows "✅ Present: Surya (92%)"
```

Two modes:
- **Enroll mode** — capture a student's face a few times, store their name +
  roll number + averaged embedding in SQLite. (One-time per student.)
- **Attendance mode** — live recognise faces and log `present` with timestamp.

---

## 3. Folder structure

```
FaceAttend/
├── backend/
│   ├── app.py              # FastAPI server (routes + startup)
│   ├── engine.py           # InsightFace + anti-spoof + matching logic
│   ├── db.py               # SQLite helpers (students, attendance)
│   └── requirements.txt
├── frontend/
│   ├── index.html          # camera UI (enroll + attendance tabs)
│   ├── app.js              # getUserMedia, capture, POST to backend
│   └── style.css
├── models/                 # ONNX models live here (see §5)
│   └── (buffalo_l/, anti_spoof.onnx)
├── data/
│   └── attendance.db       # SQLite file (auto-created)
├── docs/
│   └── PROJECT_GUIDE.md    # this file
├── run.bat                 # double-click: starts server + opens browser
└── README.md
```

---

## 4. Setup (do once, on the target laptop)

```bash
# 1. Python 3.10–3.11 recommended
python -m venv .venv
.venv\Scripts\activate

# 2. Install packages
pip install fastapi "uvicorn[standard]" insightface onnxruntime numpy opencv-python pillow python-multipart
#   For a Windows GPU (AMD/Intel/NVIDIA), instead of onnxruntime use:
#   pip install onnxruntime-directml
```

- First run of InsightFace **downloads `buffalo_l` once** (internet needed only
  this one time) and caches it in `~/.insightface/models/`. After that it's
  fully offline. For a truly offline handoff, copy that cached folder into
  `models/` and point the code at it (the guide's `engine.py` supports a local
  `root=`).

---

## 5. Models to place in `models/`

| File | Where it comes from |
|---|---|
| `buffalo_l/` (det + rec .onnx) | auto-downloaded by InsightFace first run, or copy from `~/.insightface/models/buffalo_l` |
| `anti_spoof.onnx` (MiniFASNetV2) | export from Silent-Face-Anti-Spoofing repo, or use its provided ONNX |

---

## 6. Running it — the minimal shareable flow

The whole thing ships as one folder with two batch files. On the target laptop:

| Step | Action |
|---|---|
| 1 | Install Python 3.11 (tick **"Add to PATH"**) — skip if already installed |
| 2 | Double-click **`setup.bat`** (once) — installs everything + downloads models |
| 3 | Double-click **`run.bat`** — opens the app at `http://localhost:8000`, click **Allow** for camera |

That's it. `SETUP_FOR_SURYA.txt` in the root has this in plain language for the friend.

Manual equivalent: `uvicorn backend.app:app --host 127.0.0.1 --port 8000`.

> Dev note (this build machine only): a fresh venv's `pip` can hit
> `CERTIFICATE_VERIFY_FAILED` if the machine runs HTTPS-intercepting antivirus
> (e.g. Avast). Fix for testing: add
> `--trusted-host pypi.org --trusted-host files.pythonhosted.org`.
> Surya's laptop normally won't need this, so `setup.bat` is kept clean.

---

## 7. IMPORTANT — building without a webcam here

**This laptop has no webcam. The friend's laptop (where it will be demoed) does.**
So we build and test everything *as if* a webcam exists, and the app is written
so the camera "just works" on any machine that has one. To let us verify logic
here without a camera, the app includes a **dev fallback**:

- The frontend has an **"Upload image"** button next to "Use camera". On a
  machine with no webcam, `getUserMedia` fails gracefully and the UI switches to
  file-upload, feeding the exact same `/api/recognize` endpoint.
- This means: **all backend AI (detect → liveness → embed → match) is fully
  testable here using sample face images**, and the live-camera path lights up
  automatically on Surya's laptop with zero code changes.

Demo checklist for the friend's laptop:
1. `run.bat` → browser opens, click **Allow** on the camera permission prompt.
2. Enroll 3–5 students (their name + roll, capture face 3×).
3. Switch to Attendance → faces get marked present live.
4. Show anti-spoofing: hold a **photo** of a face to the camera → it rejects it
   as SPOOF. This is the "wow" moment for the evaluators.
5. Open the attendance table / export CSV to show the records.

---

## 8. Accuracy & tuning notes (for the viva)

- **Cosine threshold** ~0.35–0.45 (on normalized ArcFace embeddings). Lower =
  more lenient, higher = stricter. Tune on the friend's laptop lighting.
- Enroll each student **3–5 times** and average the embeddings → far more robust
  to angle/lighting.
- For 30–100 students, brute-force NumPy match is **sub-millisecond** — no FAISS.
- If CPU-only is slow, `onnxruntime-directml` uses the laptop GPU with a one-line
  provider change.
- Anti-spoofing runs on the cropped face *before* recognition, so photos and
  phone-screen replays are rejected up front.

---

## 9. Talking points (why each choice) — for the report

- **InsightFace** because it bundles SOTA detection (SCRFD) + recognition
  (ArcFace) in one ONNX pipeline — one dependency, offline, research-grade.
- **ONNX Runtime** because it's the same engine InsightFace ships, and switches
  CPU↔GPU without touching model code.
- **Silent-Face anti-spoofing** because attendance systems are trivially cheated
  with a photo; a 600 KB liveness check closes that hole cheaply.
- **SQLite** because a one-laptop offline app needs zero database setup.
- **FastAPI + vanilla JS** because the browser only needs the camera; keeping all
  AI in Python is simpler, faster, and more accurate than in-browser models.
```

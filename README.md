# FaceAttend — AI Face Recognition Attendance System

Offline attendance system for college. Runs on one Windows laptop, opens in the
browser at `localhost`, uses the laptop webcam to recognise students and mark
attendance. No internet needed after the one-time model download.

**Full details, architecture, setup and demo steps → [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md)**

## Quick start
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn backend.app:app --host 127.0.0.1 --port 8000
# open http://localhost:8000
```
Or just double-click `run.bat`.

## Stack
InsightFace (SCRFD detect + ArcFace embed) · ONNX Runtime · Silent-Face
anti-spoofing · NumPy cosine match · FastAPI · vanilla-JS webcam · SQLite.

> Note: developed on a laptop without a webcam; the camera path activates
> automatically on any machine with one, and an image-upload fallback allows
> full testing without a camera. Recognition models are research/non-commercial
> (fine for academic use).

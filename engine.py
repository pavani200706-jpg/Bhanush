"""
Face engine for FaceAttend.

Pipeline:
  detect (SCRFD)  ->  anti-spoof (Silent-Face MiniFASNet, optional)  ->
  embed (ArcFace 512-d)  ->  cosine match vs enrolled students.

All models run locally via ONNX Runtime. buffalo_l is auto-downloaded by
InsightFace on first use (internet needed once), then cached and offline.
Anti-spoofing activates automatically if .onnx models are present in
models/anti_spoof/ — otherwise recognition still works and liveness is
reported as "disabled".
"""
import os
import glob
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(HERE, "..", "models")
ANTISPOOF_DIR = os.path.join(MODELS_DIR, "anti_spoof")

# Cosine similarity threshold on normalized ArcFace embeddings.
# same person typically > 0.45 ; different person < 0.30.
MATCH_THRESHOLD = float(os.environ.get("FACEATTEND_THRESHOLD", "0.38"))
# Liveness real-probability threshold (only used if anti-spoof models present)
LIVENESS_THRESHOLD = float(os.environ.get("FACEATTEND_LIVENESS", "0.55"))


def _softmax(x):
    x = x - np.max(x)
    e = np.exp(x)
    return e / np.sum(e)


class FaceEngine:
    def __init__(self):
        self.app = None
        self.antispoof = []
        self.provider = "cpu"
        self._load_insightface()
        self._load_antispoof()

    # ---------------- InsightFace (detect + embed) ----------------
    def _load_insightface(self):
        from insightface.app import FaceAnalysis
        import onnxruntime as ort

        avail = ort.get_available_providers()
        if "CUDAExecutionProvider" in avail:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]; self.provider = "cuda"
        elif "DmlExecutionProvider" in avail:
            providers = ["DmlExecutionProvider", "CPUExecutionProvider"]; self.provider = "directml"
        else:
            providers = ["CPUExecutionProvider"]; self.provider = "cpu"

        # Prefer a local copy of the model pack if it was bundled for offline use.
        local_root = MODELS_DIR if os.path.isdir(os.path.join(MODELS_DIR, "models", "buffalo_l")) \
            else os.path.expanduser("~/.insightface")
        self.app = FaceAnalysis(name="buffalo_l", root=local_root, providers=providers)
        ctx_id = 0 if self.provider != "cpu" else -1
        self.app.prepare(ctx_id=ctx_id, det_size=(640, 640))
        print(f"[engine] InsightFace ready on: {self.provider}")

    # ---------------- Anti-spoofing (optional) ----------------
    def _load_antispoof(self):
        if not os.path.isdir(ANTISPOOF_DIR):
            print("[engine] anti-spoof: no models/anti_spoof folder -> liveness DISABLED")
            return
        import onnxruntime as ort
        files = sorted(glob.glob(os.path.join(ANTISPOOF_DIR, "*.onnx")))
        for f in files:
            try:
                sess = ort.InferenceSession(f, providers=["CPUExecutionProvider"])
                name = os.path.basename(f)
                first = name.split("_")[0]
                scale = None if first == "org" else float(first)
                size = 80
                for tok in name.split("_"):
                    if "x" in tok and tok.replace("x", "").isdigit():
                        size = int(tok.split("x")[0]); break
                self.antispoof.append({"sess": sess, "scale": scale, "size": size, "name": name})
                print(f"[engine] anti-spoof loaded: {name} (scale={scale}, size={size})")
            except Exception as e:
                print(f"[engine] anti-spoof skip {f}: {e}")
        if not self.antispoof:
            print("[engine] anti-spoof: no usable models -> liveness DISABLED")

    @property
    def liveness_enabled(self):
        return len(self.antispoof) > 0

    def _crop_with_scale(self, img, bbox, scale):
        src_h, src_w = img.shape[:2]
        x1, y1, x2, y2 = bbox
        box_w, box_h = x2 - x1, y2 - y1
        if scale is None:
            return cv2.resize(img, (80, 80))
        scale = min((src_h - 1) / box_h, min((src_w - 1) / box_w, scale))
        nw, nh = box_w * scale, box_h * scale
        cx, cy = x1 + box_w / 2.0, y1 + box_h / 2.0
        lx, ly = cx - nw / 2.0, cy - nh / 2.0
        rx, ry = cx + nw / 2.0, cy + nh / 2.0
        if lx < 0: rx -= lx; lx = 0
        if ly < 0: ry -= ly; ly = 0
        if rx > src_w - 1: lx -= (rx - src_w + 1); rx = src_w - 1
        if ry > src_h - 1: ly -= (ry - src_h + 1); ry = src_h - 1
        return img[int(ly):int(ry), int(lx):int(rx)]

    def check_liveness(self, img_bgr, bbox):
        """Returns (is_real, real_prob). If no models -> (True, None)."""
        if not self.antispoof:
            return True, None
        total = np.zeros(3, dtype=np.float32)
        for m in self.antispoof:
            crop = self._crop_with_scale(img_bgr, bbox, m["scale"])
            if crop.size == 0:
                continue
            crop = cv2.resize(crop, (m["size"], m["size"])).astype(np.float32) / 255.0
            blob = np.transpose(crop, (2, 0, 1))[None, ...]
            inp = m["sess"].get_inputs()[0].name
            out = m["sess"].run(None, {inp: blob})[0][0]
            total += _softmax(out)
        real_prob = float(total[1] / max(len(self.antispoof), 1))
        return real_prob >= LIVENESS_THRESHOLD, real_prob

    # ---------------- detect + embed ----------------
    def analyze(self, img_bgr):
        """Returns list of faces: {bbox, embedding(normalized), det_score, area}."""
        faces = self.app.get(img_bgr)
        out = []
        for f in faces:
            emb = np.asarray(f.embedding, dtype=np.float32)
            n = np.linalg.norm(emb)
            if n > 0:
                emb = emb / n
            x1, y1, x2, y2 = [int(v) for v in f.bbox]
            out.append({"bbox": (x1, y1, x2, y2), "embedding": emb,
                        "det_score": float(f.det_score),
                        "area": (x2 - x1) * (y2 - y1)})
        return out

    def largest_face(self, img_bgr):
        faces = self.analyze(img_bgr)
        if not faces:
            return None
        return max(faces, key=lambda f: f["area"])

    # ---------------- matching ----------------
    @staticmethod
    def match(query_emb, gallery_mat, meta, threshold=None):
        """Cosine match. gallery already L2-normalized. Returns (meta, score) or (None, best)."""
        if gallery_mat.shape[0] == 0:
            return None, 0.0
        thr = MATCH_THRESHOLD if threshold is None else threshold
        sims = gallery_mat @ query_emb
        idx = int(np.argmax(sims))
        best = float(sims[idx])
        if best >= thr:
            return meta[idx], best
        return None, best


# module-level singleton (loaded once at server startup)
_engine = None

def get_engine():
    global _engine
    if _engine is None:
        _engine = FaceEngine()
    return _engine

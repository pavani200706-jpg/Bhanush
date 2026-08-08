"""
One-time model prefetch. Triggers InsightFace to download the buffalo_l pack
(detection + recognition) and caches it locally so the app runs offline after.
Also creates the anti_spoof folder and (best-effort) fetches the liveness models.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(HERE, "..", "models")
ANTISPOOF_DIR = os.path.join(MODELS_DIR, "anti_spoof")
os.makedirs(ANTISPOOF_DIR, exist_ok=True)


def fetch_buffalo():
    print(">> Preparing InsightFace buffalo_l (detection + recognition)...")
    from insightface.app import FaceAnalysis
    app = FaceAnalysis(name="buffalo_l")
    app.prepare(ctx_id=-1, det_size=(640, 640))   # ctx_id -1 = CPU
    print(">> buffalo_l ready and cached.")


def fetch_antispoof():
    """Best-effort: pull the two Silent-Face MiniFASNet ONNX models.
    If it fails (no net / URL moved), recognition still works; liveness stays off
    until you drop the .onnx files into models/anti_spoof/ manually."""
    have = [f for f in os.listdir(ANTISPOOF_DIR) if f.endswith(".onnx")]
    if have:
        print(f">> anti-spoof models already present: {have}")
        return
    urls = {
        "2.7_80x80_MiniFASNetV2.onnx":
            "https://raw.githubusercontent.com/QingHeYang/Silent-Face-Anti-Spoofing-onnx/main/onnx/2.7_80x80_MiniFASNetV2.onnx",
        "4_0_0_80x80_MiniFASNetV1SE.onnx":
            "https://raw.githubusercontent.com/QingHeYang/Silent-Face-Anti-Spoofing-onnx/main/onnx/4_0_0_80x80_MiniFASNetV1SE.onnx",
    }
    import urllib.request
    ok = 0
    for name, url in urls.items():
        dst = os.path.join(ANTISPOOF_DIR, name)
        try:
            print(f">> downloading anti-spoof: {name}")
            urllib.request.urlretrieve(url, dst)
            if os.path.getsize(dst) > 10000:
                ok += 1
            else:
                os.remove(dst)
        except Exception as e:
            print(f"   (skipped {name}: {e})")
    if ok:
        print(f">> anti-spoof ready ({ok} model(s)).")
    else:
        print(">> anti-spoof models not fetched. App still works; liveness OFF.")
        print("   To enable later: put the MiniFASNet .onnx files in models/anti_spoof/")


if __name__ == "__main__":
    try:
        fetch_buffalo()
    except Exception as e:
        print("!! buffalo_l download failed:", e)
        print("   Check internet and re-run setup.bat.")
        sys.exit(1)
    try:
        fetch_antispoof()
    except Exception as e:
        print("   anti-spoof step skipped:", e)
    print(">> Model setup done.")

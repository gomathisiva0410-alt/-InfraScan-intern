import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import numpy as np, cv2
from app.ai import engine as E

def synth(crack=True, seed=0):
    rng = np.random.default_rng(seed)
    img = (rng.normal(150, 12, (600, 800, 3))).clip(0, 255).astype(np.uint8)
    img = cv2.GaussianBlur(img, (0, 0), 1.2)
    if crack:
        pts = np.array([[80, 120], [250, 220], [420, 300], [600, 480], [720, 520]], np.int32)
        cv2.polylines(img, [pts], False, (40, 40, 40), 5)
        cv2.polylines(img, [np.array([[420, 300], [520, 200], [600, 150]], np.int32)], False, (50, 50, 50), 3)
    return img

def enc(img): return cv2.imencode(".png", img)[1].tobytes()

def test_crack_detected_and_measured():
    r, pre, mask = E.analyze(enc(synth(True)), "INS-T", "Bridges")
    assert r["cracks"], "crack should be found"
    c = r["cracks"][0]; print(c, r["severity"], r["priority"], r["crackDensityPct"])
    assert c["lengthPx"] > 500 and 3 < c["avgWidthPx"] < 9
    assert r["calibrated"] is False and "lengthMm" not in c       # no fake mm
    assert r["severity"] != "No Visible Damage"

def test_clean_surface():
    r, *_ = E.analyze(enc(synth(False)), "INS-T")
    print(r["cracks"], r["severity"])
    assert r["severity"] == "No Visible Damage"

def test_calibrated_units():
    r, *_ = E.analyze(enc(synth(True)), px_per_mm=4.0)
    assert r["calibrated"] and "lengthMm" in r["cracks"][0]

def test_quality_flags():
    dark = (synth(False) * 0.15).astype(np.uint8)
    q = E.assess_quality(dark); assert not q["passed"] and any("dark" in i for i in q["issues"])
    blur = cv2.GaussianBlur(synth(False), (0, 0), 12)
    assert any("blur" in i.lower() for i in E.assess_quality(blur)["issues"])
    img = synth(True); h = E.assess_quality(img)["hash"]
    assert any("duplicate" in i for i in E.assess_quality(img, seen_hashes={h})["issues"])

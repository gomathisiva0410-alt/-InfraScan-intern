"""InfraScan image-analysis engine (classical CV baseline).

Covers PDF modules 3 (validation), 4 (preprocessing), 6 (segmentation),
9 (geometry), 10 (severity) and 16 (priority).

IMPORTANT: segmentation here is classical (black-hat + threshold + morphology),
NOT a trained deep-learning model. Crack *type* is a geometric heuristic, not a
trained classifier. Severity thresholds are PLACEHOLDERS that must be validated
against engineering standards (PDF sec.10). Output is decision support only.
The `model_version` field makes this explicit; swap `segment_cracks` for a
U-Net/YOLO inference call once trained weights exist.
"""
from __future__ import annotations
import hashlib, math
import cv2
import numpy as np
from skimage.morphology import skeletonize

MODEL_VERSION = "classical-cv-0.1 (no trained model)"
SEVERITIES = ["No Visible Damage", "Minor Damage", "Moderate Damage", "Severe Damage",
              "Critical / Requires Urgent Engineering Review"]
PRIORITIES = ["Routine Monitoring", "Low Priority", "Medium Priority", "High Priority",
              "Urgent Engineering Review"]
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MIN_SIDE, MAX_BYTES = 256, 10 * 1024 * 1024


def decode(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unsupported or corrupt image.")
    return img


# ---- Module 3: validation & quality assessment ---------------------------
def assess_quality(img: np.ndarray, size_bytes: int = 0, seen_hashes=()) -> dict:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    blur = float(cv2.Laplacian(g, cv2.CV_64F).var())
    bright = float(g.mean())
    # perceptual-ish hash for duplicate detection
    small = cv2.resize(g, (8, 8), interpolation=cv2.INTER_AREA)
    ahash = hashlib.md5((small > small.mean()).tobytes()).hexdigest()
    issues = []
    if min(h, w) < MIN_SIDE: issues.append(f"Resolution too low ({w}x{h}); minimum side {MIN_SIDE}px.")
    if size_bytes > MAX_BYTES: issues.append("File larger than 10 MB.")
    if blur < 60: issues.append("Image appears blurred.")
    if bright < 50: issues.append("Image is too dark (low light).")
    if bright > 210: issues.append("Image is over-exposed.")
    if ahash in seen_hashes: issues.append("Possible duplicate of an already uploaded image.")
    return {"width": w, "height": h, "blurScore": round(blur, 1), "brightness": round(bright, 1),
            "hash": ahash, "issues": issues, "passed": not issues}


# ---- Module 4: preprocessing ---------------------------------------------
def preprocess(img: np.ndarray, max_side: int = 1024) -> np.ndarray:
    h, w = img.shape[:2]
    s = max_side / max(h, w)
    if s < 1: img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    img = cv2.fastNlMeansDenoisingColored(img, None, 5, 5, 7, 15)           # noise reduction
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)       # contrast / brightness
    return cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)


# ---- Module 6: segmentation (classical baseline) -------------------------
def segment_cracks(pre: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Returns (binary mask 0/255, per-pixel darkness response 0..1)."""
    g = cv2.cvtColor(pre, cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g, (3, 3), 0)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    bh = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, k)                         # dark thin structures
    t, mask = cv2.threshold(bh, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t = max(t, 18)                                                          # floor avoids texture noise
    mask = (bh > t).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    clean = np.zeros_like(mask)
    min_area = max(40, int(0.00015 * mask.size))
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        elong = max(w, h) / max(1, min(w, h))
        if area >= min_area and (elong >= 2.0 or max(w, h) > 0.15 * max(mask.shape)):  # drop blobs
            clean[lab == i] = 255
    return clean, bh.astype(np.float32) / 255.0


# ---- Module 9: geometry ---------------------------------------------------
def _neighbors(sk: np.ndarray) -> np.ndarray:
    return cv2.filter2D(sk.astype(np.uint8), -1, np.ones((3, 3), np.float32), borderType=cv2.BORDER_CONSTANT) - sk


def measure(mask: np.ndarray, px_per_mm: float | None = None) -> dict:
    """Per-crack and global measurements. Pixels unless a scale is supplied."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    dist = cv2.distanceTransform((mask > 0).astype(np.uint8), cv2.DIST_L2, 5)
    sk_all = skeletonize(mask > 0)
    cracks = []
    for i in range(1, n):
        comp = lab == i
        sk = sk_all & comp
        length = float(sk.sum() * 1.1)                       # ~ diagonal-step correction
        if length < 5: continue
        widths = dist[sk] * 2.0
        ys, xs = np.nonzero(comp)
        pts = np.column_stack([xs, ys]).astype(np.float32)
        (vx, vy, _, _) = cv2.fitLine(pts, cv2.DIST_L2, 0, 0.01, 0.01).ravel()
        ang = (math.degrees(math.atan2(vy, vx)) + 180) % 180
        nb = _neighbors(sk)
        branches = int(((nb >= 3) & sk).sum() > 0) and int(cv2.connectedComponents(((nb >= 3) & sk).astype(np.uint8))[0] - 1)
        cracks.append({"lengthPx": round(length, 1), "avgWidthPx": round(float(widths.mean()), 2),
                       "maxWidthPx": round(float(widths.max()), 2), "areaPx": int(comp.sum()),
                       "orientationDeg": round(ang, 1), "branchPoints": branches,
                       "bbox": [int(stats[i][0]), int(stats[i][1]), int(stats[i][2]), int(stats[i][3])]})
    cracks.sort(key=lambda c: -c["lengthPx"])
    for k, c in enumerate(cracks, 1): c["id"] = k
    total_area = sum(c["areaPx"] for c in cracks)
    out = {"cracks": cracks, "crackDensityPct": round(100 * total_area / mask.size, 3),
           "calibrated": bool(px_per_mm), "unit": "mm" if px_per_mm else "px"}
    if px_per_mm:   # scale conversion only when a real reference exists (PDF sec.9)
        for c in cracks:
            for k in ("lengthPx", "avgWidthPx", "maxWidthPx"): c[k.replace("Px", "Mm")] = round(c[k] / px_per_mm, 2)
            c["areaMm2"] = round(c["areaPx"] / px_per_mm ** 2, 1)
    return out


def crack_type(c: dict, img_shape) -> str:
    """Geometric HEURISTIC (not a trained classifier). Labels follow PDF sec.7."""
    a, b, w = c["orientationDeg"], c["branchPoints"], c["avgWidthPx"]
    if b >= 4: return "Alligator/map cracking"
    if w < 2.0: return "Hairline crack"
    if a < 20 or a > 160: return "Horizontal crack"
    if 70 <= a <= 110: return "Vertical crack"
    if b >= 2: return "Random/irregular crack"
    return "Diagonal crack"


# ---- Module 10 & 16: severity / priority (RULE-BASED, placeholder thresholds)
def severity(m: dict) -> tuple[int, list[str]]:
    cr = m["cracks"]
    if not cr: return 0, ["No crack structures detected."]
    mx = max(c["maxWidthPx"] for c in cr); ln = max(c["lengthPx"] for c in cr); d = m["crackDensityPct"]
    score, why = 1, []
    if mx > 4 or ln > 150 or d > 0.5: score = 2
    if mx > 8 or ln > 400 or d > 1.5: score = 3
    if mx > 14 or d > 4.0: score = 4
    why.append(f"max width {mx}px, longest crack {ln}px, density {d}% (placeholder thresholds)")
    if len(cr) >= 5 and score < 4: score += 1; why.append("multiple cracks (>=5) raised severity one level")
    return score, why


def priority(sev: int, asset_type: str = "", progression: str | None = None) -> str:
    p = sev
    if asset_type in {"Bridges", "Dams", "Tunnels"} and sev >= 2: p += 1   # asset importance
    if progression == "growing" and p < 4: p += 1
    return PRIORITIES[min(p, 4)]


# ---- Orchestrator ---------------------------------------------------------
def analyze(data: bytes, inspection_id: str = "", asset_type: str = "", px_per_mm: float | None = None) -> dict:
    img = decode(data)
    q = assess_quality(img, len(data))
    pre = preprocess(img)
    mask, _ = segment_cracks(pre)
    m = measure(mask, px_per_mm)
    for c in m["cracks"]: c["type"] = crack_type(c, pre.shape); c["confidence"] = None  # no calibrated model confidence
    sev, why = severity(m)
    return {"inspectionId": inspection_id, "sample": False, "modelVersion": MODEL_VERSION, "quality": q,
            **m, "surfaceDamage": [],  # needs a trained multi-class model (PDF sec.8)
            "severity": SEVERITIES[sev], "severityRationale": why, "priority": priority(sev, asset_type),
            "reviewStatus": "Pending engineer review", "explainability": False,
            "disclaimer": "Image-based decision support only; not a structural safety evaluation."}, pre, mask


def overlay(pre: np.ndarray, mask: np.ndarray, result: dict) -> np.ndarray:
    o = pre.copy(); o[mask > 0] = (0, 0, 255)
    for c in result["cracks"]:
        x, y, w, h = c["bbox"]; cv2.rectangle(o, (x, y), (x + w, y + h), (0, 200, 255), 2)
    return o

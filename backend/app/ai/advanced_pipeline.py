"""Extended image processing, explainability response mapping, and historical alignment.

Builds directly on `app/ai/engine.py` without modifying its baseline behavior.
"""
from __future__ import annotations
import time
from typing import Any, Optional
import cv2
import numpy as np
from app.ai import engine


def reduce_shadows(img: np.ndarray) -> np.ndarray:
    """Illumination normalization in LAB space to attenuate uneven surface shadows."""
    rgb_planes = cv2.split(img)
    result_planes = []
    kernel = np.ones((7, 7), np.uint8)
    for plane in rgb_planes:
        dilated = cv2.dilate(plane, kernel)
        bg = cv2.medianBlur(dilated, 21)
        diff = 255 - cv2.absdiff(plane, bg)
        norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX, dtype=cv2.CV_8UC1)
        result_planes.append(norm)
    shadow_free = cv2.merge(result_planes)
    # Blend with original to preserve crack contrast
    return cv2.addWeighted(img, 0.65, shadow_free, 0.35, 0)


def extract_roi(img: np.ndarray, roi_bbox: Optional[list[int]] = None) -> tuple[np.ndarray, list[int]]:
    """Crop region of interest [x, y, w, h] if supplied, else return full image."""
    h, w = img.shape[:2]
    if not roi_bbox or len(roi_bbox) != 4:
        return img, [0, 0, w, h]
    x, y, rw, rh = [int(v) for v in roi_bbox]
    x = max(0, min(x, w - 1))
    y = max(0, min(y, h - 1))
    x2 = max(x + 1, min(x + rw, w))
    y2 = max(y + 1, min(y + rh, h))
    return img[y:y2, x:x2], [x, y, x2 - x, y2 - y]


def correct_perspective(img: np.ndarray, src_points: Optional[list[list[float]]] = None) -> tuple[np.ndarray, bool]:
    """Apply 4-point homography perspective correction when calibration corners are given."""
    if not src_points or len(src_points) != 4:
        return img, False
    pts = np.array(src_points, dtype=np.float32)
    width_top = np.linalg.norm(pts[1] - pts[0])
    width_bot = np.linalg.norm(pts[2] - pts[3])
    max_w = max(64, int(max(width_top, width_bot)))
    height_left = np.linalg.norm(pts[3] - pts[0])
    height_right = np.linalg.norm(pts[2] - pts[1])
    max_h = max(64, int(max(height_left, height_right)))
    dst = np.array([[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]], dtype=np.float32)
    mat = cv2.getPerspectiveTransform(pts, dst)
    warped = cv2.warpPerspective(img, mat, (max_w, max_h))
    return warped, True


def tile_image(img: np.ndarray, tile_size: int = 512, overlap: int = 64) -> list[dict[str, Any]]:
    """Split large images into overlapping tiles for inspection / high-res inference."""
    h, w = img.shape[:2]
    if max(h, w) <= tile_size:
        return [{"x": 0, "y": 0, "w": w, "h": h, "tile": img}]
    step = max(64, tile_size - overlap)
    tiles = []
    for y in range(0, h, step):
        for x in range(0, w, step):
            x2 = min(x + tile_size, w)
            y2 = min(y + tile_size, h)
            tiles.append({"x": x, "y": y, "w": x2 - x, "h": y2 - y, "tile": img[y:y2, x:x2]})
    return tiles


def advanced_preprocess(
    img: np.ndarray,
    apply_shadow_reduction: bool = False,
    src_points: Optional[list[list[float]]] = None,
    roi_bbox: Optional[list[int]] = None,
    enable_tiling: bool = False,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Run extended Module 4 pipeline + baseline engine.preprocess."""
    t0 = time.perf_counter()
    steps = ["decode"]
    cur = img.copy()

    cur, persp_done = correct_perspective(cur, src_points)
    if persp_done:
        steps.append("perspective_correction")

    cur, applied_roi = extract_roi(cur, roi_bbox)
    if roi_bbox:
        steps.append("roi_extraction")

    if apply_shadow_reduction:
        cur = reduce_shadows(cur)
        steps.append("shadow_reduction")

    pre = engine.preprocess(cur)
    steps.extend(["resize_max_1024", "fastNlMeansDenoisingColored", "clahe_lab_normalization"])

    tile_count = 1
    if enable_tiling:
        tiles = tile_image(pre)
        tile_count = len(tiles)
        steps.append(f"tiling_{tile_count}")

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    meta = {
        "pipeline_steps": steps,
        "shadow_reduced": apply_shadow_reduction,
        "perspective_corrected": persp_done,
        "roi_bbox": applied_roi,
        "tiled": enable_tiling,
        "tile_count": tile_count,
        "processing_ms": elapsed_ms,
    }
    return pre, meta


def generate_response_heatmap(pre: np.ndarray, response_map: np.ndarray) -> np.ndarray:
    """Create a jet colormap overlay of the black-hat crack response (NOT Grad-CAM)."""
    norm = np.clip(response_map * 255.0, 0, 255).astype(np.uint8)
    heat = cv2.applyColorMap(norm, cv2.COLORMAP_JET)
    return cv2.addWeighted(pre, 0.55, heat, 0.45, 0)


def compare_inspections(
    prev_bytes: bytes,
    curr_bytes: bytes,
    px_per_mm: Optional[float] = None,
) -> dict[str, Any]:
    """Module 15: Align previous & current images via ORB + Homography and estimate crack progression."""
    prev_img = engine.decode(prev_bytes)
    curr_img = engine.decode(curr_bytes)

    prev_res, prev_pre, prev_mask = engine.analyze(prev_bytes, px_per_mm=px_per_mm)
    curr_res, curr_pre, curr_mask = engine.analyze(curr_bytes, px_per_mm=px_per_mm)

    h, w = curr_pre.shape[:2]
    prev_resized = cv2.resize(prev_pre, (w, h), interpolation=cv2.INTER_AREA)
    prev_mask_resized = cv2.resize(prev_mask, (w, h), interpolation=cv2.INTER_NEAREST)

    g1 = cv2.cvtColor(prev_resized, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(curr_pre, cv2.COLOR_BGR2GRAY)

    orb = cv2.ORB_create(1000)
    kp1, des1 = orb.detectAndCompute(g1, None)
    kp2, des2 = orb.detectAndCompute(g2, None)

    aligned_prev = prev_resized
    aligned_prev_mask = prev_mask_resized
    matched_count = 0
    alignment_score = 0.0
    alignment_method = "resize_only (insufficient keypoints)"

    if des1 is not None and des2 is not None and len(kp1) >= 8 and len(kp2) >= 8:
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = sorted(bf.match(des1, des2), key=lambda m: m.distance)
        good = matches[: min(80, len(matches))]
        matched_count = len(good)
        if len(good) >= 6:
            src_pts = np.float32([kp1[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
            dst_pts = np.float32([kp2[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
            H, inliers = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 5.0)
            if H is not None and inliers is not None and int(inliers.sum()) >= 4:
                aligned_prev = cv2.warpPerspective(prev_resized, H, (w, h))
                aligned_prev_mask = cv2.warpPerspective(prev_mask_resized, H, (w, h), flags=cv2.INTER_NEAREST)
                alignment_score = round(float(inliers.sum()) / max(1, len(good)), 3)
                alignment_method = "ORB_RANSAC_homography"

    # Build visual diff overlay: green = previous crack pixels, red = new crack pixels, yellow = persistent
    prev_bin = aligned_prev_mask > 0
    curr_bin = curr_mask > 0
    diff_vis = curr_pre.copy()
    diff_vis[prev_bin & ~curr_bin] = (0, 200, 0)
    diff_vis[~prev_bin & curr_bin] = (0, 0, 255)
    diff_vis[prev_bin & curr_bin] = (0, 220, 255)

    prev_len = sum(c["lengthPx"] for c in prev_res["cracks"])
    curr_len = sum(c["lengthPx"] for c in curr_res["cracks"])
    prev_max_w = max((c["maxWidthPx"] for c in prev_res["cracks"]), default=0.0)
    curr_max_w = max((c["maxWidthPx"] for c in curr_res["cracks"]), default=0.0)

    density_delta = round(curr_res["crackDensityPct"] - prev_res["crackDensityPct"], 3)
    length_delta = round(curr_len - prev_len, 1)
    width_delta = round(curr_max_w - prev_max_w, 2)

    if density_delta > 0.1 or length_delta > 25 or width_delta > 0.5:
        prog_status = "growing"
    elif density_delta < -0.1:
        prog_status = "reduced_or_repaired"
    else:
        prog_status = "stable"

    prev_sev_idx = engine.SEVERITIES.index(prev_res["severity"])
    curr_sev_idx = engine.SEVERITIES.index(curr_res["severity"])
    if curr_sev_idx > prev_sev_idx:
        sev_change = f"Increased ({prev_res['severity']} -> {curr_res['severity']})"
    elif curr_sev_idx < prev_sev_idx:
        sev_change = f"Decreased ({prev_res['severity']} -> {curr_res['severity']})"
    else:
        sev_change = f"Unchanged ({curr_res['severity']})"

    reliable_note = (
        "Image registration completed via ORB+RANSAC."
        if alignment_score >= 0.3
        else "Low keypoint alignment score; viewpoints may differ. Reliable physical progression requires comparable viewpoints and calibrated scale."
    )

    return {
        "alignment_method": alignment_method,
        "alignment_score": alignment_score,
        "matched_keypoints": matched_count,
        "density_delta_pct": density_delta,
        "length_delta_px": length_delta,
        "width_delta_px": width_delta,
        "severity_change": sev_change,
        "progression_status": prog_status,
        "previous_summary": {
            "crack_count": len(prev_res["cracks"]),
            "density_pct": prev_res["crackDensityPct"],
            "total_length_px": round(prev_len, 1),
            "max_width_px": prev_max_w,
            "severity": prev_res["severity"],
        },
        "current_summary": {
            "crack_count": len(curr_res["cracks"]),
            "density_pct": curr_res["crackDensityPct"],
            "total_length_px": round(curr_len, 1),
            "max_width_px": curr_max_w,
            "severity": curr_res["severity"],
        },
        "note": reliable_note,
        "diff_image": diff_vis,
    }

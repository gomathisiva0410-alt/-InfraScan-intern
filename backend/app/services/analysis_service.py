from __future__ import annotations
import hashlib
import time
import uuid
from pathlib import Path
from typing import Any, Optional
import cv2
import numpy as np
from sqlalchemy.orm import Session

from app.ai import engine
from app.ai.advanced_pipeline import advanced_preprocess, generate_response_heatmap
from app.ai.dl_models import dl_registry
from app.config import get_settings
from app.models.entities import (
    AnalysisResult,
    Asset,
    ClassificationResult,
    CrackDetectionResult,
    CrackMeasurement,
    ImageProcessingRecord,
    Inspection,
    Notification,
    SegmentationResult,
    SeverityAssessment,
    SurfaceDamageResult,
    UploadedImage,
)

settings = get_settings()


def _save_png(folder: str, prefix: str, arr: np.ndarray) -> str:
    root = Path(settings.STORAGE_DIR) / folder
    root.mkdir(parents=True, exist_ok=True)
    name = f"{prefix}_{uuid.uuid4().hex[:10]}.png"
    out_path = root / name
    cv2.imwrite(str(out_path), arr)
    return f"{folder}/{name}"


def save_and_validate_upload(
    db: Session,
    inspection: Inspection,
    filename: str,
    content_type: str,
    data: bytes,
    px_per_mm: Optional[float] = None,
    shadow_reduction: bool = False,
) -> UploadedImage:
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise ValueError(f"{filename}: file exceeds 10 MB limit.")
    if content_type not in {"image/jpeg", "image/png", "image/webp", "image/jpg"}:
        raise ValueError(f"{filename}: unsupported image type '{content_type}'. Use JPEG, PNG, or WebP.")

    img = engine.decode(data)
    sha256 = hashlib.sha256(data).hexdigest()

    existing_hashes = {
        r[0]
        for r in db.query(UploadedImage.phash)
        .filter(UploadedImage.asset_id == inspection.asset_id)
        .all()
    }
    quality = engine.assess_quality(img, len(data), seen_hashes=existing_hashes)

    ext = Path(filename).suffix.lower() or ".png"
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".png"
    rel_orig = f"uploads/{inspection.id}_{uuid.uuid4().hex[:8]}{ext}"
    orig_abs = Path(settings.STORAGE_DIR) / rel_orig
    orig_abs.parent.mkdir(parents=True, exist_ok=True)
    orig_abs.write_bytes(data)

    pre, proc_meta = advanced_preprocess(img, apply_shadow_reduction=shadow_reduction)
    rel_pre = _save_png("preprocessed", inspection.id, pre)

    rec = UploadedImage(
        inspection_id=inspection.id,
        asset_id=inspection.asset_id,
        original_filename=filename,
        stored_path=rel_orig,
        preprocessed_path=rel_pre,
        content_type=content_type,
        size_bytes=len(data),
        width=quality["width"],
        height=quality["height"],
        sha256_hash=sha256,
        phash=quality["hash"],
        quality_passed=quality["passed"],
        blur_score=quality["blurScore"],
        brightness=quality["brightness"],
        quality_issues=quality["issues"],
        calibration_px_per_mm=px_per_mm or inspection.px_per_mm,
        camera_metadata={"filename": filename},
    )
    db.add(rec)
    db.flush()

    proc_rec = ImageProcessingRecord(
        image_id=rec.id,
        pipeline_steps=proc_meta["pipeline_steps"],
        shadow_reduced=proc_meta["shadow_reduced"],
        perspective_corrected=proc_meta["perspective_corrected"],
        roi_bbox=proc_meta["roi_bbox"],
        tiled=proc_meta["tiled"],
        tile_count=proc_meta["tile_count"],
        processing_ms=proc_meta["processing_ms"],
    )
    db.add(proc_rec)
    db.commit()
    db.refresh(rec)
    return rec


def run_analysis_for_image(
    db: Session,
    inspection: Inspection,
    image_rec: UploadedImage,
    px_per_mm: Optional[float] = None,
    shadow_reduction: bool = False,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    orig_abs = Path(settings.STORAGE_DIR) / image_rec.stored_path
    data = orig_abs.read_bytes()
    img = engine.decode(data)

    scale = px_per_mm or image_rec.calibration_px_per_mm or inspection.px_per_mm
    asset = db.query(Asset).filter(Asset.id == inspection.asset_id).first()
    asset_type = asset.type if asset else ""

    pre, proc_meta = advanced_preprocess(img, apply_shadow_reduction=shadow_reduction)
    mask, response_map = engine.segment_cracks(pre)
    m = engine.measure(mask, scale)

    for c in m["cracks"]:
        c["type"] = engine.crack_type(c, pre.shape)
        c["confidence"] = None  # Classical heuristic: no calibrated DL model confidence

    sev_idx, sev_why = engine.severity(m)
    sev_label = engine.SEVERITIES[sev_idx]
    pri_label = engine.priority(sev_idx, asset_type)
    surface_damages = dl_registry.detect_surface_damage(pre)

    result_payload = {
        "inspectionId": inspection.id,
        "sample": False,
        "modelVersion": engine.MODEL_VERSION,
        "quality": {
            "width": image_rec.width,
            "height": image_rec.height,
            "blurScore": image_rec.blur_score,
            "brightness": image_rec.brightness,
            "hash": image_rec.phash,
            "issues": image_rec.quality_issues,
            "passed": image_rec.quality_passed,
        },
        **m,
        "surfaceDamage": surface_damages,
        "severity": sev_label,
        "severityRationale": sev_why,
        "priority": pri_label,
        "reviewStatus": inspection.review_status or "Pending engineer review",
        "explainability": False,
        "explainabilityMethod": "classical-darkness-response-map (not Grad-CAM)",
        "disclaimer": "Image-based decision support only; not a structural safety evaluation.",
    }

    overlay_img = engine.overlay(pre, mask, result_payload)
    heatmap_img = generate_response_heatmap(pre, response_map)

    rel_pre = _save_png("preprocessed", inspection.id, pre)
    rel_mask = _save_png("masks", inspection.id, mask)
    rel_overlay = _save_png("overlays", inspection.id, overlay_img)
    rel_heatmap = _save_png("heatmaps", inspection.id, heatmap_img)

    image_rec.preprocessed_path = rel_pre
    image_rec.mask_path = rel_mask
    image_rec.overlay_path = rel_overlay
    image_rec.heatmap_path = rel_heatmap
    db.add(image_rec)

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    analysis_row = AnalysisResult(
        inspection_id=inspection.id,
        image_id=image_rec.id,
        model_version=engine.MODEL_VERSION,
        crack_density_pct=m["crackDensityPct"],
        calibrated=m["calibrated"],
        unit=m["unit"],
        severity=sev_label,
        severity_rationale=sev_why,
        priority=pri_label,
        explainability=False,
        explainability_note="Classical black-hat response overlay generated; Grad-CAM requires trained CNN weights.",
        disclaimer=result_payload["disclaimer"],
        raw_payload=result_payload,
        inference_ms=elapsed_ms,
    )
    db.add(analysis_row)
    db.flush()

    seg_row = SegmentationResult(
        analysis_id=analysis_row.id,
        image_id=image_rec.id,
        mask_path=rel_mask,
        crack_pixel_count=int((mask > 0).sum()),
        total_pixel_count=int(mask.size),
        crack_density_pct=m["crackDensityPct"],
        model_name=engine.MODEL_VERSION,
    )
    db.add(seg_row)

    for c in m["cracks"]:
        det = CrackDetectionResult(
            analysis_id=analysis_row.id,
            image_id=image_rec.id,
            crack_index=c["id"],
            bbox=c["bbox"],
            confidence=None,
            detector_model="classical-connected-components",
            label="crack",
        )
        db.add(det)
        db.flush()

        cls_row = ClassificationResult(
            crack_detection_id=det.id,
            crack_type=c["type"],
            orientation_deg=c["orientationDeg"],
            branch_points=c["branchPoints"],
            confidence=None,
            method="geometric_heuristic",
            classifier_model="heuristic-orientation-branching",
        )
        db.add(cls_row)

        meas = CrackMeasurement(
            analysis_id=analysis_row.id,
            crack_index=c["id"],
            crack_type=c["type"],
            length_px=c["lengthPx"],
            avg_width_px=c["avgWidthPx"],
            max_width_px=c["maxWidthPx"],
            area_px=c["areaPx"],
            orientation_deg=c["orientationDeg"],
            branch_points=c["branchPoints"],
            calibrated=m["calibrated"],
            length_mm=c.get("lengthMm"),
            avg_width_mm=c.get("avgWidthMm"),
            max_width_mm=c.get("maxWidthMm"),
            area_mm2=c.get("areaMm2"),
            uncertainty_note="Calibrated via supplied px/mm scale" if m["calibrated"] else "Uncalibrated pixel measurement",
        )
        db.add(meas)

    for sd in surface_damages:
        db.add(
            SurfaceDamageResult(
                analysis_id=analysis_row.id,
                image_id=image_rec.id,
                category=sd["category"],
                bbox=sd.get("bbox"),
                confidence=sd.get("confidence"),
                method=sd.get("method", "yolo_model"),
                detector_model="surface_damage_yolo",
            )
        )

    sev_rec = SeverityAssessment(
        inspection_id=inspection.id,
        image_id=image_rec.id,
        severity=sev_label,
        priority=pri_label,
        rationale=sev_why,
        factors={
            "crack_count": len(m["cracks"]),
            "crack_density_pct": m["crackDensityPct"],
            "max_width_px": max((c["maxWidthPx"] for c in m["cracks"]), default=0.0),
            "max_length_px": max((c["lengthPx"] for c in m["cracks"]), default=0.0),
            "asset_type": asset_type,
        },
        engineering_disclaimer="Provisional placeholder thresholds; qualified engineering review required before safety decisions.",
        is_provisional=True,
        model_version=engine.MODEL_VERSION,
    )
    db.add(sev_rec)

    inspection.severity = sev_label
    inspection.priority = pri_label
    inspection.confidence = None
    inspection.model_version = engine.MODEL_VERSION
    inspection.status = "Pending Review" if sev_idx >= 2 else "Completed"
    inspection.review_status = "Pending engineer review"
    db.add(inspection)

    # Trigger Module 20 notifications
    if len(m["cracks"]) > 0:
        db.add(
            Notification(
                type="Damage detected",
                level="Low" if sev_idx < 2 else "Medium",
                text=f"{inspection.id} ({inspection.asset_id}): {len(m['cracks'])} crack region(s) detected ({sev_label}).",
                asset_id=inspection.asset_id,
                inspection_id=inspection.id,
            )
        )
    if sev_idx >= 3:
        db.add(
            Notification(
                type="Severe damage identified" if sev_idx == 3 else "Engineering review required",
                level="High" if sev_idx == 3 else "Critical",
                text=f"{inspection.asset_id}: {sev_label} flagged in {inspection.id}. Qualified engineering review required (not a structural safety verdict).",
                asset_id=inspection.asset_id,
                inspection_id=inspection.id,
            )
        )
    else:
        db.add(
            Notification(
                type="Inspection completed",
                level="Informational",
                text=f"Analysis finished for {inspection.id} ({sev_label}).",
                asset_id=inspection.asset_id,
                inspection_id=inspection.id,
            )
        )

    db.commit()
    return build_analysis_response(db, inspection.id)


def build_analysis_response(db: Session, inspection_id: str) -> dict[str, Any]:
    inspection = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not inspection:
        raise ValueError("Inspection not found.")

    latest = (
        db.query(AnalysisResult)
        .filter(AnalysisResult.inspection_id == inspection_id)
        .order_by(AnalysisResult.id.desc())
        .first()
    )
    img_rec = (
        db.query(UploadedImage)
        .filter(UploadedImage.inspection_id == inspection_id)
        .order_by(UploadedImage.id.desc())
        .first()
    )

    if not latest:
        return {
            "inspectionId": inspection.id,
            "sample": False,
            "modelVersion": inspection.model_version,
            "quality": None,
            "cracks": [],
            "surfaceDamage": [],
            "crackDensityPct": 0.0,
            "calibrated": False,
            "unit": "px",
            "severity": inspection.severity if inspection.severity != "—" else "No Visible Damage",
            "severityRationale": ["No image has been analyzed for this inspection yet."],
            "priority": inspection.priority if inspection.priority != "—" else "Routine Monitoring",
            "reviewStatus": inspection.review_status,
            "explainability": False,
            "explainabilityMethod": "none",
            "images": None,
            "disclaimer": "Image-based decision support only; not a structural safety evaluation.",
        }

    payload = dict(latest.raw_payload or {})
    payload["inspectionId"] = inspection.id
    payload["reviewStatus"] = inspection.review_status
    payload["reviewedBy"] = inspection.reviewed_by
    payload["reviewNotes"] = inspection.review_notes
    payload["inferenceMs"] = latest.inference_ms
    if img_rec:
        payload["images"] = {
            "imageId": img_rec.id,
            "originalUrl": f"/api/images/file/{img_rec.stored_path}",
            "preprocessedUrl": f"/api/images/file/{img_rec.preprocessed_path}" if img_rec.preprocessed_path else None,
            "overlayUrl": f"/api/images/file/{img_rec.overlay_path}" if img_rec.overlay_path else None,
            "maskUrl": f"/api/images/file/{img_rec.mask_path}" if img_rec.mask_path else None,
            "heatmapUrl": f"/api/images/file/{img_rec.heatmap_path}" if img_rec.heatmap_path else None,
        }
    return payload

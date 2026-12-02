from __future__ import annotations
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.ai import engine
from app.ai.advanced_pipeline import advanced_preprocess
from app.ai.dl_models import dl_registry
from app.config import get_settings
from app.database import get_db
from app.models.entities import Asset, Inspection, Report, UploadedImage, User
from app.services.analysis_service import run_analysis_for_image, save_and_validate_upload
from app.services.security import log_audit, require_permission

router = APIRouter(prefix="/api", tags=["Images & AI Pipeline"])
settings = get_settings()


@router.post("/images/upload")
async def upload_images(
    request: Request,
    images: list[UploadFile] = File(...),
    assetId: str = Form(...),
    date: str = Form(...),
    inspector: str = Form(...),
    notes: str = Form(""),
    inspectionId: Optional[str] = Form(None),
    px_per_mm: Optional[float] = Form(None),
    shadow_reduction: bool = Form(False),
    current: User = Depends(require_permission("images:upload")),
    db: Session = Depends(get_db),
):
    asset = db.query(Asset).filter(Asset.id == assetId).first()
    if not asset:
        raise HTTPException(status_code=404, detail=f"Asset '{assetId}' not found.")

    if inspectionId:
        insp = db.query(Inspection).filter(Inspection.id == inspectionId).first()
        if not insp:
            raise HTTPException(status_code=404, detail=f"Inspection '{inspectionId}' not found.")
    else:
        existing = [int(x.id.split("-")[-1]) for x in db.query(Inspection.id).all() if x.id.split("-")[-1].isdigit()]
        next_n = (max(existing) + 1) if existing else 1
        insp = Inspection(
            id=f"INS-2026-{next_n:03d}",
            asset_id=assetId,
            date=date,
            inspector=inspector.strip(),
            notes=notes,
            px_per_mm=px_per_mm,
            status="In Progress",
        )
        db.add(insp)
        db.commit()
        db.refresh(insp)

    uploaded_items = []
    latest_analysis = None
    for uf in images:
        raw = await uf.read()
        try:
            img_rec = save_and_validate_upload(
                db,
                insp,
                uf.filename or "upload.png",
                uf.content_type or "image/png",
                raw,
                px_per_mm=px_per_mm,
                shadow_reduction=shadow_reduction,
            )
            latest_analysis = run_analysis_for_image(
                db,
                insp,
                img_rec,
                px_per_mm=px_per_mm,
                shadow_reduction=shadow_reduction,
            )
            uploaded_items.append({
                "imageId": img_rec.id,
                "filename": img_rec.original_filename,
                "width": img_rec.width,
                "height": img_rec.height,
                "quality": {
                    "passed": img_rec.quality_passed,
                    "blurScore": img_rec.blur_score,
                    "brightness": img_rec.brightness,
                    "issues": img_rec.quality_issues,
                },
                "originalUrl": f"/api/images/file/{img_rec.stored_path}",
                "overlayUrl": f"/api/images/file/{img_rec.overlay_path}" if img_rec.overlay_path else None,
            })
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Ensure a Report metadata entry exists for this inspection
    rpt_id = f"RPT-{insp.id.replace('INS-', '')}"
    if not db.query(Report).filter(Report.id == rpt_id).first():
        db.add(
            Report(
                id=rpt_id,
                inspection_id=insp.id,
                asset_id=insp.asset_id,
                title=f"Inspection Report {insp.id}",
                model_version=insp.model_version,
                summary_json={"severity": insp.severity, "priority": insp.priority},
                generated_by=current.name,
            )
        )
        db.commit()

    log_audit(db, "IMAGES_UPLOADED_AND_ANALYZED", "inspection", insp.id, user=current, details={"count": len(uploaded_items)}, request=request)
    return {
        "ok": True,
        "inspectionId": insp.id,
        "message": f"Uploaded {len(uploaded_items)} image(s) and completed baseline analysis for {insp.id}.",
        "uploaded": uploaded_items,
        "analysis": latest_analysis,
    }


@router.get("/images/file/{folder}/{filename}")
def get_stored_image(folder: str, filename: str):
    if folder not in {"uploads", "preprocessed", "masks", "overlays", "heatmaps", "comparisons"}:
        raise HTTPException(status_code=400, detail="Invalid image folder.")
    safe_name = Path(filename).name
    target = Path(settings.STORAGE_DIR) / folder / safe_name
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(str(target))


@router.post("/ai/quality-check")
async def ai_quality_check(image: UploadFile = File(...), current: User = Depends(require_permission("images:upload"))):
    raw = await image.read()
    try:
        img = engine.decode(raw)
        return engine.assess_quality(img, len(raw))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/ai/preprocess")
async def ai_preprocess(
    image: UploadFile = File(...),
    shadow_reduction: bool = Form(False),
    enable_tiling: bool = Form(False),
    current: User = Depends(require_permission("analysis:run")),
):
    raw = await image.read()
    img = engine.decode(raw)
    pre, meta = advanced_preprocess(img, apply_shadow_reduction=shadow_reduction, enable_tiling=enable_tiling)
    return {"shape": list(pre.shape), **meta}


@router.post("/ai/detect")
async def ai_detect(image: UploadFile = File(...), current: User = Depends(require_permission("analysis:run"))):
    raw = await image.read()
    res, _, _ = engine.analyze(raw)
    caps = dl_registry.check_capabilities()
    return {
        "model": caps["yolo_detection"]["path"] or "classical-connected-components-fallback",
        "weightsAvailable": caps["yolo_detection"]["available"],
        "detections": [{"id": c["id"], "bbox": c["bbox"], "label": "crack", "confidence": c["confidence"]} for c in res["cracks"]],
    }


@router.post("/ai/segment")
async def ai_segment(image: UploadFile = File(...), current: User = Depends(require_permission("analysis:run"))):
    raw = await image.read()
    res, _, mask = engine.analyze(raw)
    return {
        "model": res["modelVersion"],
        "crackPixelCount": int((mask > 0).sum()),
        "totalPixelCount": int(mask.size),
        "crackDensityPct": res["crackDensityPct"],
    }


@router.post("/ai/classify")
async def ai_classify(image: UploadFile = File(...), current: User = Depends(require_permission("analysis:run"))):
    raw = await image.read()
    res, _, _ = engine.analyze(raw)
    return {
        "method": "geometric_heuristic",
        "classifications": [{"id": c["id"], "type": c["type"], "orientationDeg": c["orientationDeg"], "confidence": c["confidence"]} for c in res["cracks"]],
    }


@router.post("/ai/surface-damage")
async def ai_surface_damage(image: UploadFile = File(...), current: User = Depends(require_permission("analysis:run"))):
    raw = await image.read()
    img = engine.decode(raw)
    caps = dl_registry.check_capabilities()
    findings = dl_registry.detect_surface_damage(img)
    return {
        "weightsAvailable": caps["surface_damage"]["available"],
        "note": "No trained multi-class surface damage weights loaded; returning empty findings." if not caps["surface_damage"]["available"] else "Surface damage detection executed.",
        "surfaceDamage": findings,
    }


@router.post("/ai/measure")
async def ai_measure(
    image: UploadFile = File(...),
    px_per_mm: Optional[float] = Form(None),
    current: User = Depends(require_permission("analysis:run")),
):
    raw = await image.read()
    res, _, _ = engine.analyze(raw, px_per_mm=px_per_mm)
    return {"calibrated": res["calibrated"], "unit": res["unit"], "crackDensityPct": res["crackDensityPct"], "cracks": res["cracks"]}


@router.post("/ai/severity")
async def ai_severity(
    image: UploadFile = File(...),
    asset_type: str = Form(""),
    current: User = Depends(require_permission("analysis:run")),
):
    raw = await image.read()
    res, _, _ = engine.analyze(raw, asset_type=asset_type)
    return {
        "severity": res["severity"],
        "priority": res["priority"],
        "rationale": res["severityRationale"],
        "disclaimer": res["disclaimer"],
    }

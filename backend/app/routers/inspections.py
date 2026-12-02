from __future__ import annotations
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import AnalysisResult, Asset, Inspection, Notification, UploadedImage, User
from app.schemas.schemas import InspectionCreate, InspectionReviewRequest
from app.services.analysis_service import build_analysis_response, run_analysis_for_image
from app.services.security import log_audit, require_permission

router = APIRouter(prefix="/api/inspections", tags=["Inspections"])


def _serialize_inspection(insp: Inspection, db: Session) -> dict:
    img_count = db.query(UploadedImage).filter(UploadedImage.inspection_id == insp.id).count()
    latest = (
        db.query(AnalysisResult)
        .filter(AnalysisResult.inspection_id == insp.id)
        .order_by(AnalysisResult.id.desc())
        .first()
    )
    defect_count = len((latest.raw_payload or {}).get("cracks", [])) if latest else 0
    return {
        "id": insp.id,
        "assetId": insp.asset_id,
        "date": insp.date,
        "inspector": insp.inspector,
        "status": insp.status,
        "notes": insp.notes,
        "px_per_mm": insp.px_per_mm,
        "severity": insp.severity,
        "priority": insp.priority,
        "confidence": insp.confidence,
        "modelVersion": insp.model_version,
        "reviewStatus": insp.review_status,
        "reviewedBy": insp.reviewed_by,
        "reviewNotes": insp.review_notes,
        "images": img_count,
        "defects": defect_count,
    }


@router.get("")
def list_inspections(
    asset_id: str | None = None,
    status_filter: str | None = None,
    current: User = Depends(require_permission("inspections:read")),
    db: Session = Depends(get_db),
):
    q = db.query(Inspection)
    if asset_id:
        q = q.filter(Inspection.asset_id == asset_id)
    if status_filter:
        q = q.filter(Inspection.status == status_filter)
    rows = q.order_by(Inspection.date.desc(), Inspection.id.desc()).all()
    return [_serialize_inspection(x, db) for x in rows]


@router.get("/{inspection_id}")
def get_inspection(inspection_id: str, current: User = Depends(require_permission("inspections:read")), db: Session = Depends(get_db)):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    return _serialize_inspection(insp, db)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_inspection(
    body: InspectionCreate,
    request: Request,
    current: User = Depends(require_permission("inspections:create")),
    db: Session = Depends(get_db),
):
    asset = db.query(Asset).filter(Asset.id == body.assetId).first()
    if not asset:
        raise HTTPException(status_code=404, detail=f"Asset {body.assetId} not found.")
    existing = [
        int(x.id.split("-")[-1])
        for x in db.query(Inspection.id).all()
        if x.id.split("-")[-1].isdigit()
    ]
    next_n = (max(existing) + 1) if existing else 1
    insp_id = f"INS-2026-{next_n:03d}"

    insp = Inspection(
        id=insp_id,
        asset_id=body.assetId,
        date=body.date,
        inspector=body.inspector.strip(),
        status=body.status,
        notes=body.notes,
        px_per_mm=body.px_per_mm,
        severity="—",
        priority="—",
        confidence=None,
    )
    db.add(insp)
    db.add(
        Notification(
            type="Inspection assigned",
            level="Informational",
            text=f"{insp_id} ({body.assetId}) assigned to {body.inspector}.",
            asset_id=body.assetId,
            inspection_id=insp_id,
        )
    )
    db.commit()
    db.refresh(insp)
    log_audit(db, "INSPECTION_CREATED", "inspection", insp.id, user=current, status_code=201, request=request)
    return _serialize_inspection(insp, db)


@router.get("/{inspection_id}/analysis")
def get_inspection_analysis(inspection_id: str, current: User = Depends(require_permission("analysis:read")), db: Session = Depends(get_db)):
    try:
        return build_analysis_response(db, inspection_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{inspection_id}/analyze")
def rerun_inspection_analysis(
    inspection_id: str,
    request: Request,
    px_per_mm: float | None = None,
    shadow_reduction: bool = False,
    current: User = Depends(require_permission("analysis:run")),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    img_rec = (
        db.query(UploadedImage)
        .filter(UploadedImage.inspection_id == inspection_id)
        .order_by(UploadedImage.id.desc())
        .first()
    )
    if not img_rec:
        raise HTTPException(status_code=400, detail="No image uploaded for this inspection yet.")
    res = run_analysis_for_image(db, insp, img_rec, px_per_mm=px_per_mm, shadow_reduction=shadow_reduction)
    log_audit(db, "ANALYSIS_EXECUTED", "inspection", insp.id, user=current, request=request)
    return res


@router.post("/{inspection_id}/review")
def review_inspection(
    inspection_id: str,
    body: InspectionReviewRequest,
    request: Request,
    current: User = Depends(require_permission("inspections:review")),
    db: Session = Depends(get_db),
):
    insp = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not insp:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    insp.review_status = body.review_status
    insp.review_notes = body.notes
    insp.reviewed_by = current.name
    insp.reviewed_at = datetime.now(timezone.utc)
    if body.override_severity:
        insp.severity = body.override_severity
    if body.override_priority:
        insp.priority = body.override_priority
    if "confirm" in body.review_status.lower() or "reviewed" in body.review_status.lower():
        insp.status = "Completed"
    else:
        insp.status = "Pending Review"
        db.add(
            Notification(
                type="Engineering review required",
                level="High",
                text=f"{insp.id} ({insp.asset_id}) flagged for engineering review by {current.name}.",
                asset_id=insp.asset_id,
                inspection_id=insp.id,
            )
        )
    db.commit()
    log_audit(db, "INSPECTION_REVIEWED", "inspection", insp.id, user=current, details={"review_status": body.review_status}, request=request)
    return _serialize_inspection(insp, db)

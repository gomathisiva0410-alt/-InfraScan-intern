from __future__ import annotations
import uuid
from pathlib import Path
from typing import Optional
import cv2
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai import engine
from app.ai.advanced_pipeline import compare_inspections
from app.config import get_settings
from app.database import get_db
from app.models.entities import Asset, HistoricalComparison, Inspection, UploadedImage, User
from app.services.security import log_audit, require_permission

router = APIRouter(prefix="/api", tags=["Mapping & Historical Analysis"])
settings = get_settings()

COLORS = ["#16a34a", "#84cc16", "#f59e0b", "#ea580c", "#dc2626"]


class CompareRequest(BaseModel):
    assetId: str
    previousInspectionId: Optional[str] = None
    currentInspectionId: Optional[str] = None
    px_per_mm: Optional[float] = None


@router.get("/map/geojson")
def map_geojson(
    type: str | None = None,
    severity_index: int | None = None,
    region: str | None = None,
    current: User = Depends(require_permission("map:read")),
    db: Session = Depends(get_db),
):
    assets = db.query(Asset).all()
    inspections = db.query(Inspection).filter(Inspection.status == "Completed").all()
    features = []

    for a in assets:
        if a.lat is None or a.lng is None:
            continue
        if type and a.type != type:
            continue
        if region and region.lower() not in a.location.lower():
            continue
        asset_insps = sorted([x for x in inspections if x.asset_id == a.id], key=lambda x: x.date, reverse=True)
        latest = asset_insps[0] if asset_insps else None
        sev_idx = engine.SEVERITIES.index(latest.severity) if latest and latest.severity in engine.SEVERITIES else -1
        if severity_index is not None and sev_idx != severity_index:
            continue

        color = COLORS[sev_idx] if sev_idx >= 0 else "#6b7280"
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [a.lng, a.lat]},
            "properties": {
                "assetId": a.id,
                "name": a.name,
                "type": a.type,
                "location": a.location,
                "latestInspectionId": latest.id if latest else None,
                "latestDate": latest.date if latest else None,
                "severity": latest.severity if latest else "Not yet inspected",
                "severityIndex": sev_idx,
                "priority": latest.priority if latest else "—",
                "color": color,
                "isHotspot": sev_idx >= 2,
                "inspectionCount": len(asset_insps),
            },
        })
    return {"type": "FeatureCollection", "features": features}


@router.get("/map/hotspots")
def map_hotspots(current: User = Depends(require_permission("map:read")), db: Session = Depends(get_db)):
    geo = map_geojson(current=current, db=db)
    hotspots = [f["properties"] | {"coordinates": f["geometry"]["coordinates"]} for f in geo["features"] if f["properties"]["isHotspot"]]
    regions: dict[str, dict] = {}
    for f in geo["features"]:
        p = f["properties"]
        reg = p["location"]
        bucket = regions.setdefault(reg, {"region": reg, "assets": 0, "hotspots": 0, "maxSeverityIndex": -1})
        bucket["assets"] += 1
        if p["isHotspot"]:
            bucket["hotspots"] += 1
        bucket["maxSeverityIndex"] = max(bucket["maxSeverityIndex"], p["severityIndex"])
    return {"hotspots": hotspots, "regions": list(regions.values())}


@router.get("/map/routes")
def map_routes(current: User = Depends(require_permission("map:read")), db: Session = Depends(get_db)):
    geo = map_geojson(current=current, db=db)
    ordered = sorted(
        geo["features"],
        key=lambda f: (-f["properties"]["severityIndex"], f["properties"]["assetId"]),
    )
    waypoints = [
        {
            "order": idx + 1,
            "assetId": f["properties"]["assetId"],
            "name": f["properties"]["name"],
            "lat": f["geometry"]["coordinates"][1],
            "lng": f["geometry"]["coordinates"][0],
            "severity": f["properties"]["severity"],
        }
        for idx, f in enumerate(ordered)
    ]
    return {"route": waypoints, "coordinates": [[w["lat"], w["lng"]] for w in waypoints]}


@router.get("/history/{asset_id}")
def asset_history(asset_id: str, current: User = Depends(require_permission("history:read")), db: Session = Depends(get_db)):
    asset = db.query(Asset).filter(Asset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found.")
    inspections = (
        db.query(Inspection)
        .filter(Inspection.asset_id == asset_id, Inspection.status == "Completed")
        .order_by(Inspection.date.asc())
        .all()
    )
    timeline = []
    for ins in inspections:
        img = db.query(UploadedImage).filter(UploadedImage.inspection_id == ins.id).order_by(UploadedImage.id.desc()).first()
        timeline.append({
            "id": ins.id,
            "date": ins.date,
            "inspector": ins.inspector,
            "severity": ins.severity,
            "priority": ins.priority,
            "modelVersion": ins.model_version,
            "originalUrl": f"/api/images/file/{img.stored_path}" if img else None,
            "overlayUrl": f"/api/images/file/{img.overlay_path}" if img and img.overlay_path else None,
        })
    comparisons = (
        db.query(HistoricalComparison)
        .filter(HistoricalComparison.asset_id == asset_id)
        .order_by(HistoricalComparison.id.desc())
        .limit(5)
        .all()
    )
    return {
        "asset": {"id": asset.id, "name": asset.name, "type": asset.type, "location": asset.location},
        "maintenanceHistory": asset.history,
        "timeline": timeline,
        "comparisons": [
            {
                "id": c.id,
                "previousInspectionId": c.previous_inspection_id,
                "currentInspectionId": c.current_inspection_id,
                "alignmentMethod": c.alignment_method,
                "alignmentScore": c.alignment_score,
                "densityDeltaPct": c.density_delta_pct,
                "lengthDeltaPx": c.length_delta_px,
                "widthDeltaPx": c.width_delta_px,
                "severityChange": c.severity_change,
                "progressionStatus": c.progression_status,
                "diffOverlayUrl": f"/api/images/file/{c.comparison_overlay_path}" if c.comparison_overlay_path else None,
                "notes": c.notes,
            }
            for c in comparisons
        ],
    }


@router.post("/history/compare")
def run_historical_comparison(
    body: CompareRequest,
    request: Request,
    current: User = Depends(require_permission("history:read")),
    db: Session = Depends(get_db),
):
    completed = (
        db.query(Inspection)
        .filter(Inspection.asset_id == body.assetId, Inspection.status == "Completed")
        .order_by(Inspection.date.asc())
        .all()
    )
    if len(completed) < 2 and not (body.previousInspectionId and body.currentInspectionId):
        raise HTTPException(status_code=400, detail="At least 2 completed inspections are needed for progression comparison.")

    prev_id = body.previousInspectionId or completed[0].id
    curr_id = body.currentInspectionId or completed[-1].id
    prev_img = db.query(UploadedImage).filter(UploadedImage.inspection_id == prev_id).order_by(UploadedImage.id.desc()).first()
    curr_img = db.query(UploadedImage).filter(UploadedImage.inspection_id == curr_id).order_by(UploadedImage.id.desc()).first()

    if not prev_img or not curr_img:
        raise HTTPException(status_code=400, detail="Both inspections must have uploaded images to align and compare.")

    prev_bytes = (Path(settings.STORAGE_DIR) / prev_img.stored_path).read_bytes()
    curr_bytes = (Path(settings.STORAGE_DIR) / curr_img.stored_path).read_bytes()
    cmp_res = compare_inspections(prev_bytes, curr_bytes, px_per_mm=body.px_per_mm)

    diff_arr = cmp_res.pop("diff_image")
    diff_name = f"cmp_{body.assetId}_{uuid.uuid4().hex[:8]}.png"
    diff_rel = f"comparisons/{diff_name}"
    diff_abs = Path(settings.STORAGE_DIR) / diff_rel
    diff_abs.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(diff_abs), diff_arr)

    rec = HistoricalComparison(
        asset_id=body.assetId,
        previous_inspection_id=prev_id,
        current_inspection_id=curr_id,
        alignment_method=cmp_res["alignment_method"],
        alignment_score=cmp_res["alignment_score"],
        matched_keypoints=cmp_res["matched_keypoints"],
        density_delta_pct=cmp_res["density_delta_pct"],
        length_delta_px=cmp_res["length_delta_px"],
        width_delta_px=cmp_res["width_delta_px"],
        severity_change=cmp_res["severity_change"],
        progression_status=cmp_res["progression_status"],
        comparison_overlay_path=diff_rel,
        notes=cmp_res["note"],
    )
    db.add(rec)
    db.commit()
    log_audit(db, "HISTORICAL_COMPARISON_RUN", "asset", body.assetId, user=current, request=request)

    return {
        "previousInspectionId": prev_id,
        "currentInspectionId": curr_id,
        "previousOriginalUrl": f"/api/images/file/{prev_img.stored_path}",
        "currentOriginalUrl": f"/api/images/file/{curr_img.stored_path}",
        "diffOverlayUrl": f"/api/images/file/{diff_rel}",
        **cmp_res,
    }

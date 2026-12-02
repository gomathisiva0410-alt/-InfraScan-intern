from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Inspection, Notification, Report, User
from app.services.report_service import (
    build_report_dict,
    export_report_csv,
    export_report_excel,
    export_report_json,
    export_report_pdf,
)
from app.services.security import require_permission

router = APIRouter(prefix="/api", tags=["Reports & Notifications"])


@router.get("/reports")
def list_reports(current: User = Depends(require_permission("reports:read")), db: Session = Depends(get_db)):
    inspections = (
        db.query(Inspection)
        .filter(Inspection.status != "Assigned")
        .order_by(Inspection.date.desc())
        .all()
    )
    out = []
    for ins in inspections:
        rpt = db.query(Report).filter(Report.inspection_id == ins.id).first()
        out.append({
            "id": ins.id,
            "reportId": rpt.id if rpt else f"RPT-{ins.id.replace('INS-', '')}",
            "assetId": ins.asset_id,
            "date": ins.date,
            "inspector": ins.inspector,
            "status": ins.status,
            "severity": ins.severity,
            "priority": ins.priority,
            "confidence": ins.confidence,
            "model": ins.model_version,
            "reviewStatus": ins.review_status,
        })
    return out


@router.get("/reports/{inspection_id}")
def get_report(inspection_id: str, current: User = Depends(require_permission("reports:read")), db: Session = Depends(get_db)):
    try:
        return build_report_dict(db, inspection_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/reports/{inspection_id}/export")
def export_report(
    inspection_id: str,
    format: str = Query("pdf", pattern="^(pdf|csv|excel|xlsx|json)$"),
    current: User = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
):
    try:
        report = build_report_dict(db, inspection_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    fmt = format.lower()
    base_name = report["reportId"]

    if fmt == "json":
        content = export_report_json(report)
        return Response(content=content, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'})
    if fmt == "csv":
        content = export_report_csv(report)
        return Response(content=content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'})
    if fmt in {"excel", "xlsx"}:
        content = export_report_excel(report)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{base_name}.xlsx"'},
        )
    content = export_report_pdf(db, report)
    return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'})


@router.get("/notifications")
def list_notifications(current: User = Depends(require_permission("notifications:read")), db: Session = Depends(get_db)):
    rows = db.query(Notification).order_by(Notification.id.desc()).all()
    return [
        {
            "id": n.id,
            "type": n.type,
            "level": n.level,
            "text": n.text,
            "assetId": n.asset_id,
            "inspectionId": n.inspection_id,
            "read": n.read,
            "time": n.time_label or n.created_at.strftime("%Y-%m-%d %H:%M"),
        }
        for n in rows
    ]


@router.post("/notifications/{target}/read")
def mark_notification_read(target: str, current: User = Depends(require_permission("notifications:read")), db: Session = Depends(get_db)):
    if target == "all":
        db.query(Notification).update({Notification.read: True})
    else:
        try:
            nid = int(target)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid notification id.")
        n = db.query(Notification).filter(Notification.id == nid).first()
        if not n:
            raise HTTPException(status_code=404, detail="Notification not found.")
        n.read = True
    db.commit()
    return list_notifications(current=current, db=db)

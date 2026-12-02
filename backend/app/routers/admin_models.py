from __future__ import annotations
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.dl_models import dl_registry
from app.config import get_settings
from app.database import engine, get_db
from app.models.entities import (
    AnalysisResult,
    Asset,
    AuditLog,
    Inspection,
    MaintenanceTask,
    ModelVersion,
    Notification,
    UploadedImage,
    User,
)
from app.schemas.schemas import ModelRegisterRequest, SEVERITIES
from app.services.security import get_current_user, log_audit, require_roles

router = APIRouter(prefix="/api", tags=["Models, Admin & Monitoring"])
settings = get_settings()


@router.get("/models")
def list_models(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(ModelVersion).order_by(ModelVersion.id.asc()).all()
    caps = dl_registry.check_capabilities()
    return {
        "capabilities": caps,
        "models": [
            {
                "id": m.id,
                "name": m.name,
                "version": m.version,
                "taskType": m.task_type,
                "framework": m.framework,
                "architecture": m.architecture,
                "datasetName": m.dataset_name,
                "datasetVersion": m.dataset_version,
                "metrics": m.metrics,
                "weightsPath": m.weights_path,
                "weightsAvailable": m.weights_available,
                "isActive": m.is_active,
                "status": m.status,
                "notes": m.notes,
                "createdAt": m.created_at.isoformat(),
            }
            for m in rows
        ],
    }


@router.post("/models", status_code=status.HTTP_201_CREATED)
def register_model(
    body: ModelRegisterRequest,
    request: Request,
    admin: User = Depends(require_roles("Administrator", "Civil Engineer")),
    db: Session = Depends(get_db),
):
    if db.query(ModelVersion).filter(ModelVersion.version == body.version).first():
        raise HTTPException(status_code=409, detail="Model version already exists.")
    weights_ok = bool(body.weights_path and Path(body.weights_path).exists())
    m = ModelVersion(
        name=body.name,
        version=body.version,
        task_type=body.task_type,
        framework=body.framework,
        architecture=body.architecture,
        dataset_name=body.dataset_name,
        dataset_version=body.dataset_version,
        metrics=body.metrics,
        weights_path=body.weights_path,
        weights_available=weights_ok,
        is_active=False,
        status="ready" if weights_ok else "awaiting_weights",
        notes=body.notes,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    log_audit(db, "MODEL_REGISTERED", "model", m.version, user=admin, status_code=201, request=request)
    return {"id": m.id, "version": m.version, "weightsAvailable": m.weights_available, "status": m.status}


@router.post("/models/{model_id}/activate")
def activate_model(
    model_id: int,
    request: Request,
    admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
):
    m = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Model not found.")
    if not m.weights_available:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot deploy '{m.version}': trained weight file is not present ({m.weights_path}).",
        )
    db.query(ModelVersion).filter(ModelVersion.task_type == m.task_type).update({ModelVersion.is_active: False})
    m.is_active = True
    m.status = "active"
    db.commit()
    log_audit(db, "MODEL_ACTIVATED", "model", m.version, user=admin, request=request)
    return {"ok": True, "activeModel": m.version}


@router.get("/models/evaluation")
def model_evaluation_summary(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Report actual recorded evaluation runs and dataset targets without fabricating DL metrics."""
    rows = db.query(ModelVersion).all()
    eval_path = Path(settings.MODEL_WEIGHTS_DIR) / "evaluation_report.json"
    recorded_eval = None
    if eval_path.exists():
        import json
        recorded_eval = json.loads(eval_path.read_text(encoding="utf-8"))

    return {
        "recommendedDatasets": [
            {"name": "SDNET2018", "task": "Binary concrete crack classification", "availableLocally": False},
            {"name": "RDD2022", "task": "Multi-class road damage object detection (YOLO)", "availableLocally": False},
            {"name": "CrackForest (CFD)", "task": "Pixel-level crack segmentation (U-Net)", "availableLocally": False},
            {"name": "Crack500", "task": "Crack segmentation benchmarking", "availableLocally": False},
        ],
        "registeredModels": [
            {"version": m.version, "architecture": m.architecture, "weightsAvailable": m.weights_available, "metrics": m.metrics}
            for m in rows
        ],
        "recordedEvaluation": recorded_eval,
        "note": "No fabricated benchmark metrics are shown. Run ml/train_models.py on downloaded datasets to populate real validation metrics.",
    }


@router.get("/admin/audit-logs")
def get_audit_logs(
    limit: int = 100,
    admin: User = Depends(require_roles("Administrator", "Infrastructure Manager")),
    db: Session = Depends(get_db),
):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500)).all()
    return [
        {
            "id": r.id,
            "userEmail": r.user_email,
            "userRole": r.user_role,
            "action": r.action,
            "resourceType": r.resource_type,
            "resourceId": r.resource_id,
            "details": r.details,
            "statusCode": r.status_code,
            "ipAddress": r.ip_address,
            "createdAt": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/admin/health")
def system_health(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db_ok = False
    postgis_version = None
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            db_ok = True
            if settings.is_postgres:
                try:
                    postgis_version = conn.execute(text("SELECT PostGIS_Version()")).scalar()
                except Exception:
                    postgis_version = None
    except Exception:
        db_ok = False

    storage_root = Path(settings.STORAGE_DIR)
    total_bytes = sum(f.stat().st_size for f in storage_root.rglob("*") if f.is_file()) if storage_root.exists() else 0

    return {
        "status": "healthy" if db_ok else "degraded",
        "databaseBackend": "postgresql" if settings.is_postgres else "sqlite",
        "databaseConnected": db_ok,
        "postgisVersion": postgis_version,
        "counts": {
            "users": db.query(User).count(),
            "assets": db.query(Asset).count(),
            "inspections": db.query(Inspection).count(),
            "uploadedImages": db.query(UploadedImage).count(),
            "analyses": db.query(AnalysisResult).count(),
            "maintenanceTasks": db.query(MaintenanceTask).count(),
            "unreadNotifications": db.query(Notification).filter(Notification.read == False).count(),  # noqa: E712
        },
        "storageBytes": total_bytes,
        "aiCapabilities": dl_registry.check_capabilities(),
    }


@router.get("/dashboard/summary")
def dashboard_summary(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    assets = db.query(Asset).all()
    inspections = db.query(Inspection).all()
    tasks = db.query(MaintenanceTask).all()
    analyses = db.query(AnalysisResult).all()

    sev_counts = {s: sum(1 for i in inspections if i.severity == s) for s in SEVERITIES}
    avg_infer = round(sum(a.inference_ms for a in analyses) / len(analyses), 2) if analyses else 0.0
    return {
        "totalAssets": len(assets),
        "totalInspections": len(inspections),
        "completedInspections": sum(1 for i in inspections if i.status == "Completed"),
        "pendingReview": sum(1 for i in inspections if i.status == "Pending Review"),
        "totalImages": db.query(UploadedImage).count(),
        "openMaintenanceTasks": sum(1 for t in tasks if t.status != "Completed"),
        "severityDistribution": sev_counts,
        "avgInferenceMs": avg_infer,
    }

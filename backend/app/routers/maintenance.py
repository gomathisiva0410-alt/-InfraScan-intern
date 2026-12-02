from __future__ import annotations
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import Asset, Inspection, MaintenanceTask, Notification, User, WorkOrder
from app.schemas.schemas import MaintenanceTaskCreate, MaintenanceTaskUpdate, WorkOrderCreate, WorkOrderUpdate
from app.services.security import log_audit, require_permission

router = APIRouter(prefix="/api/maintenance", tags=["Maintenance & Work Orders"])


def _task_out(t: MaintenanceTask) -> dict:
    return {
        "id": t.id,
        "assetId": t.asset_id,
        "inspectionId": t.inspection_id,
        "title": t.title,
        "description": t.description,
        "priority": t.priority,
        "status": t.status,
        "assignee": t.assignee,
        "due": t.due,
        "followUp": t.follow_up,
        "review": t.review,
    }


def _wo_out(w: WorkOrder) -> dict:
    return {
        "id": w.id,
        "taskId": w.task_id,
        "assetId": w.asset_id,
        "workOrderCode": w.work_order_code,
        "scopeOfWork": w.scope_of_work,
        "assignedTeam": w.assigned_team,
        "estimatedCost": w.estimated_cost,
        "status": w.status,
        "scheduledStart": w.scheduled_start,
        "notes": w.notes,
    }


@router.get("/tasks")
def list_tasks(current: User = Depends(require_permission("maintenance:read")), db: Session = Depends(get_db)):
    rows = db.query(MaintenanceTask).order_by(MaintenanceTask.id.asc()).all()
    return [_task_out(t) for t in rows]


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_task(
    body: MaintenanceTaskCreate,
    request: Request,
    current: User = Depends(require_permission("maintenance:write")),
    db: Session = Depends(get_db),
):
    if not db.query(Asset).filter(Asset.id == body.assetId).first():
        raise HTTPException(status_code=404, detail=f"Asset {body.assetId} not found.")
    nums = [int(t.id.split("-")[-1]) for t in db.query(MaintenanceTask.id).all() if t.id.split("-")[-1].isdigit()]
    next_id = f"MT-{(max(nums) + 1) if nums else 101}"
    task = MaintenanceTask(
        id=next_id,
        asset_id=body.assetId,
        inspection_id=body.inspectionId,
        title=body.title.strip(),
        description=body.description,
        priority=body.priority,
        status=body.status,
        assignee=body.assignee,
        due=body.due,
        follow_up=body.followUp,
        review=body.review,
    )
    db.add(task)
    if body.assignee and body.assignee != "Unassigned":
        db.add(
            Notification(
                type="Maintenance task assigned",
                level="Low",
                text=f"{next_id} ({body.title}) assigned to {body.assignee}.",
                asset_id=body.assetId,
            )
        )
    db.commit()
    db.refresh(task)
    log_audit(db, "MAINTENANCE_TASK_CREATED", "maintenance_task", task.id, user=current, status_code=201, request=request)
    return _task_out(task)


@router.patch("/tasks/{task_id}")
def update_task(
    task_id: str,
    body: MaintenanceTaskUpdate,
    request: Request,
    current: User = Depends(require_permission("maintenance:write")),
    db: Session = Depends(get_db),
):
    task = db.query(MaintenanceTask).filter(MaintenanceTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Maintenance task not found.")
    data = body.model_dump(exclude_unset=True)
    if "followUp" in data:
        task.follow_up = data.pop("followUp")
    for k, v in data.items():
        setattr(task, k, v)
    db.commit()
    log_audit(db, "MAINTENANCE_TASK_UPDATED", "maintenance_task", task.id, user=current, details=data, request=request)
    return list_tasks(current=current, db=db)


@router.delete("/tasks/{task_id}")
def delete_task(
    task_id: str,
    request: Request,
    current: User = Depends(require_permission("maintenance:write")),
    db: Session = Depends(get_db),
):
    task = db.query(MaintenanceTask).filter(MaintenanceTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Maintenance task not found.")
    db.delete(task)
    db.commit()
    log_audit(db, "MAINTENANCE_TASK_DELETED", "maintenance_task", task_id, user=current, request=request)
    return {"ok": True}


@router.get("/work-orders")
def list_work_orders(current: User = Depends(require_permission("maintenance:read")), db: Session = Depends(get_db)):
    rows = db.query(WorkOrder).order_by(WorkOrder.id.desc()).all()
    return [_wo_out(w) for w in rows]


@router.post("/work-orders", status_code=status.HTTP_201_CREATED)
def create_work_order(
    body: WorkOrderCreate,
    request: Request,
    current: User = Depends(require_permission("maintenance:write")),
    db: Session = Depends(get_db),
):
    task = db.query(MaintenanceTask).filter(MaintenanceTask.id == body.task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Maintenance task not found.")
    count = db.query(WorkOrder).count() + 101
    wo = WorkOrder(
        task_id=task.id,
        asset_id=task.asset_id,
        work_order_code=f"WO-2026-{count}",
        scope_of_work=body.scope_of_work,
        assigned_team=body.assigned_team,
        estimated_cost=body.estimated_cost,
        scheduled_start=body.scheduled_start,
        notes=body.notes,
        status="Issued",
    )
    db.add(wo)
    db.commit()
    db.refresh(wo)
    log_audit(db, "WORK_ORDER_CREATED", "work_order", wo.work_order_code, user=current, status_code=201, request=request)
    return _wo_out(wo)


@router.patch("/work-orders/{wo_id}")
def update_work_order(
    wo_id: int,
    body: WorkOrderUpdate,
    request: Request,
    current: User = Depends(require_permission("maintenance:write")),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter(WorkOrder.id == wo_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(wo, k, v)
    if wo.status == "Completed":
        wo.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(wo)
    log_audit(db, "WORK_ORDER_UPDATED", "work_order", wo.work_order_code, user=current, request=request)
    return _wo_out(wo)


@router.get("/recommendations")
def maintenance_recommendations(current: User = Depends(require_permission("maintenance:read")), db: Session = Depends(get_db)):
    inspections = db.query(Inspection).filter(Inspection.severity.in_(["Moderate Damage", "Severe Damage", "Critical / Requires Urgent Engineering Review"])).all()
    existing_insp_ids = {t.inspection_id for t in db.query(MaintenanceTask).all() if t.inspection_id}
    recs = []
    for ins in inspections:
        if ins.id not in existing_insp_ids:
            recs.append({
                "inspectionId": ins.id,
                "assetId": ins.asset_id,
                "severity": ins.severity,
                "suggestedPriority": ins.priority,
                "recommendedTitle": f"Inspect & remediate {ins.severity.lower()} on {ins.asset_id}",
                "reviewRequired": ins.severity in {"Severe Damage", "Critical / Requires Urgent Engineering Review"},
            })
    return recs

from __future__ import annotations
import cv2
import numpy as np
from sqlalchemy.orm import Session

from app.models.entities import (
    Asset,
    GeographicLocation,
    Inspection,
    MaintenanceTask,
    ModelVersion,
    Notification,
    Report,
    RolePermission,
    User,
    WorkOrder,
)
from app.services.analysis_service import run_analysis_for_image, save_and_validate_upload
from app.services.security import ROLE_PERMISSIONS, hash_password


def _make_sample_crack_png(seed: int = 1, severity_level: int = 2) -> bytes:
    """Create a realistic synthetic concrete surface image with cracks for initial demo seed."""
    rng = np.random.default_rng(seed)
    img = rng.normal(162, 11, (540, 720, 3)).clip(0, 255).astype(np.uint8)
    img = cv2.GaussianBlur(img, (0, 0), 1.1)
    if severity_level >= 1:
        pts = np.array([[70, 100], [210, 190], [360, 270], [520, 390], [640, 440]], np.int32)
        cv2.polylines(img, [pts], False, (38, 38, 38), 3 + severity_level)
    if severity_level >= 2:
        pts2 = np.array([[360, 270], [450, 190], [540, 130]], np.int32)
        cv2.polylines(img, [pts2], False, (48, 48, 48), 3)
    if severity_level >= 3:
        pts3 = np.array([[180, 360], [290, 320], [360, 270]], np.int32)
        cv2.polylines(img, [pts3], False, (35, 35, 35), 5)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def seed_database(db: Session) -> None:
    if db.query(User).count() > 0:
        return

    # 1. Seed Users (including demo@infrascan.test for seamless login + all 5 PDF roles)
    default_pw = hash_password("demo123")
    users = [
        User(name="Demo User", email="demo@infrascan.test", hashed_password=default_pw, role="Civil Engineer", department="Structural Engineering"),
        User(name="Dr. L. Venkat", email="venkat@infrascan.test", hashed_password=default_pw, role="Civil Engineer", department="Structural Engineering"),
        User(name="R. Kumar", email="kumar@infrascan.test", hashed_password=default_pw, role="Infrastructure Inspector", department="Field Inspection"),
        User(name="S. Priya", email="priya@infrascan.test", hashed_password=default_pw, role="Infrastructure Inspector", department="Field Inspection"),
        User(name="A. Fathima", email="fathima@infrascan.test", hashed_password=default_pw, role="Infrastructure Inspector", department="Drone Survey"),
        User(name="M. Arun", email="arun@infrascan.test", hashed_password=default_pw, role="Maintenance Engineer", department="Asset Maintenance"),
        User(name="K. Meena", email="manager@infrascan.test", hashed_password=default_pw, role="Infrastructure Manager", department="Operations"),
        User(name="Admin User", email="admin@infrascan.test", hashed_password=default_pw, role="Administrator", department="Platform Admin"),
    ]
    db.add_all(users)
    db.flush()

    # 2. Seed Role Permissions
    for role_name, perms in ROLE_PERMISSIONS.items():
        for perm in sorted(perms):
            db.add(RolePermission(role_name=role_name, permission_code=perm, description=f"{role_name}: {perm}"))

    # 3. Seed Infrastructure Assets
    assets_data = [
        dict(id="INF-001", name="Marina Flyover", type="Bridges", location="Chennai, TN", lat=13.05, lng=80.28, year=1998, material="Prestressed concrete", department="Highways Dept.", frequency="6 months", history=["2021: Expansion joint replaced", "2024: Deck resurfacing"]),
        dict(id="INF-002", name="Adyar Retaining Wall B", type="Retaining walls", location="Adyar, Chennai", lat=13.0, lng=80.25, year=2005, material="Reinforced concrete", department="Public Works", frequency="12 months", history=["2022: Drainage repaired"]),
        dict(id="INF-003", name="Metro Tunnel Section 4", type="Tunnels", location="Anna Salai, Chennai", lat=13.06, lng=80.26, year=2014, material="Segmental lining", department="Metro Rail", frequency="3 months", history=[]),
        dict(id="INF-004", name="OMR Road Segment 12", type="Roads", location="OMR, Chennai", lat=12.9, lng=80.23, year=2011, material="Asphalt", department="Highways Dept.", frequency="6 months", history=["2023: Pothole patching"]),
        dict(id="INF-005", name="Pallikaranai Admin Block", type="Buildings", location="Pallikaranai", lat=12.94, lng=80.21, year=2009, material="RCC frame", department="Municipal Corp.", frequency="12 months", history=[]),
        dict(id="INF-006", name="Poondi Reservoir Dam", type="Dams", location="Tiruvallur Dist.", lat=13.2, lng=79.9, year=1944, material="Masonry/concrete", department="Water Resources", frequency="3 months", history=["2019: Spillway gate overhaul"]),
    ]
    for a in assets_data:
        geom_wkt = f"SRID=4326;POINT({a['lng']} {a['lat']})"
        db.add(Asset(**a, geom=geom_wkt))
        db.add(GeographicLocation(asset_id=a["id"], latitude=a["lat"], longitude=a["lng"], geom=geom_wkt, region=a["location"], severity_index=-1))

    # 4. Seed Inspections
    inspections_data = [
        dict(id="INS-2026-001", asset_id="INF-001", date="2026-10-02", inspector="R. Kumar", status="Completed", severity="Moderate Damage", priority="Medium Priority", confidence=None),
        dict(id="INS-2026-002", asset_id="INF-002", date="2026-09-18", inspector="S. Priya", status="Completed", severity="Severe Damage", priority="High Priority", confidence=None),
        dict(id="INS-2026-003", asset_id="INF-003", date="2026-10-15", inspector="R. Kumar", status="Pending Review", severity="Minor Damage", priority="Low Priority", confidence=None),
        dict(id="INS-2026-004", asset_id="INF-004", date="2026-10-28", inspector="A. Fathima", status="Assigned", severity="—", priority="—", confidence=None),
        dict(id="INS-2026-005", asset_id="INF-006", date="2026-10-30", inspector="S. Priya", status="Assigned", severity="—", priority="—", confidence=None),
        dict(id="INS-2026-006", asset_id="INF-001", date="2026-04-05", inspector="R. Kumar", status="Completed", severity="Minor Damage", priority="Routine Monitoring", confidence=None),
        dict(id="INS-2026-007", asset_id="INF-002", date="2026-03-12", inspector="S. Priya", status="Completed", severity="Moderate Damage", priority="Medium Priority", confidence=None),
        dict(id="INS-2025-008", asset_id="INF-001", date="2025-10-01", inspector="A. Fathima", status="Completed", severity="No Visible Damage", priority="Routine Monitoring", confidence=None),
    ]
    for ins in inspections_data:
        db.add(Inspection(**ins))
    db.flush()

    # 5. Seed Model Registry (honest capabilities: classical active, DL blueprints awaiting weights)
    models = [
        ModelVersion(
            name="Classical CV Crack Analyzer",
            version="classical-cv-0.1 (no trained model)",
            task_type="segmentation_and_geometry",
            framework="OpenCV + scikit-image",
            architecture="Black-hat + Otsu + Skeletonize",
            dataset_name="N/A (unsupervised classical CV)",
            dataset_version="1.0",
            metrics={"note": "Baseline classical CV; no trained DL confidence"},
            weights_available=True,
            is_active=True,
            status="active",
            notes="Operational baseline engine from app/ai/engine.py.",
        ),
        ModelVersion(
            name="YOLOv8 Crack Detector",
            version="yolov8-crack-1.0",
            task_type="detection",
            framework="PyTorch / Ultralytics",
            architecture="YOLOv8n",
            dataset_name="RDD2022 / Crack500",
            dataset_version="pending",
            metrics={},
            weights_path="weights/yolov8_crack.pt",
            weights_available=False,
            is_active=False,
            status="awaiting_weights",
            notes="Interface ready; run ml/train_models.py to train and place weights/yolov8_crack.pt.",
        ),
        ModelVersion(
            name="U-Net Crack Segmentation",
            version="unet-crack-2.0",
            task_type="segmentation",
            framework="PyTorch",
            architecture="U-Net (ResNet34 encoder)",
            dataset_name="CrackForest (CFD) / Crack500",
            dataset_version="pending",
            metrics={},
            weights_path="weights/unet_crack.pt",
            weights_available=False,
            is_active=False,
            status="awaiting_weights",
            notes="Interface ready; requires pixel-annotated segmentation dataset training.",
        ),
        ModelVersion(
            name="ResNet50 Crack Classifier",
            version="resnet50-crack-1.0",
            task_type="classification",
            framework="PyTorch",
            architecture="ResNet50",
            dataset_name="SDNET2018",
            dataset_version="pending",
            metrics={},
            weights_path="weights/resnet50_crack.pt",
            weights_available=False,
            is_active=False,
            status="awaiting_weights",
            notes="Interface ready; supports Grad-CAM once trained weights are loaded.",
        ),
        ModelVersion(
            name="SegFormer Damage Segmentation",
            version="segformer-damage-2.1",
            task_type="surface_damage",
            framework="PyTorch / Transformers",
            architecture="SegFormer-B2",
            dataset_name="Multi-class Surface Damage",
            dataset_version="pending",
            metrics={},
            weights_path="weights/surface_damage_yolo.pt",
            weights_available=False,
            is_active=False,
            status="awaiting_weights",
            notes="Multi-class spalling/corrosion/rebar interface awaiting labeled weights.",
        ),
    ]
    db.add_all(models)

    # 6. Seed Maintenance Tasks & Work Order
    tasks = [
        MaintenanceTask(id="MT-101", asset_id="INF-002", inspection_id="INS-2026-002", title="Seal and monitor wall cracks", priority="High Priority", status="In Progress", assignee="M. Arun", due="2026-11-05", follow_up="2026-12-01", review=True),
        MaintenanceTask(id="MT-102", asset_id="INF-001", inspection_id="INS-2026-001", title="Deck crack injection", priority="Medium Priority", status="Assigned", assignee="M. Arun", due="2026-11-20", follow_up="2027-01-10", review=False),
        MaintenanceTask(id="MT-103", asset_id="INF-003", inspection_id="INS-2026-003", title="Lining joint re-check", priority="Low Priority", status="Open", assignee="T. Selvi", due="2026-12-15", follow_up="2027-01-15", review=False),
        MaintenanceTask(id="MT-104", asset_id="INF-006", inspection_id="INS-2026-005", title="Spillway surface survey", priority="Urgent Engineering Review", status="Open", assignee="Unassigned", due="2026-10-27", follow_up="2026-11-10", review=True),
    ]
    db.add_all(tasks)
    db.flush()

    db.add(
        WorkOrder(
            task_id="MT-101",
            asset_id="INF-002",
            work_order_code="WO-2026-101",
            scope_of_work="Epoxy injection and surface sealing along Adyar Retaining Wall B crack segments.",
            assigned_team="Structural Repair Crew A",
            estimated_cost=45000.0,
            status="In Progress",
            scheduled_start="2026-10-20",
        )
    )

    # 7. Run genuine baseline engine analysis on synthetic inspection images for completed historical inspections
    for ins_id, seed_val, sev_lvl in [
        ("INS-2025-008", 8, 0),
        ("INS-2026-006", 6, 1),
        ("INS-2026-001", 1, 2),
        ("INS-2026-002", 2, 3),
        ("INS-2026-003", 3, 1),
    ]:
        insp_obj = db.query(Inspection).filter(Inspection.id == ins_id).first()
        if insp_obj:
            png_bytes = _make_sample_crack_png(seed=seed_val, severity_level=sev_lvl)
            img_rec = save_and_validate_upload(db, insp_obj, f"{ins_id}_surface.png", "image/png", png_bytes)
            run_analysis_for_image(db, insp_obj, img_rec)
            # Preserve historical seed status labels for INS-2026-001/002/006/2025-008
            if ins_id in {"INS-2026-001", "INS-2026-002", "INS-2026-006", "INS-2025-008"}:
                insp_obj.status = "Completed"
                insp_obj.review_status = "Reviewed"
            db.add(
                Report(
                    id=f"RPT-{ins_id.replace('INS-', '')}",
                    inspection_id=ins_id,
                    asset_id=insp_obj.asset_id,
                    title=f"Inspection Report {ins_id}",
                    model_version="classical-cv-0.1 (no trained model)",
                    summary_json={"severity": insp_obj.severity, "priority": insp_obj.priority},
                    generated_by="system",
                )
            )

    # Clear notifications generated by seed analyses and insert clean initial notifications
    db.query(Notification).delete()
    seed_notes = [
        Notification(type="Severe damage identified", level="High", text="INF-002: severe damage flagged. Qualified engineering review required.", asset_id="INF-002", inspection_id="INS-2026-002", read=False, time_label="2h ago"),
        Notification(type="Inspection assigned", level="Informational", text="INS-2026-004 assigned to A. Fathima.", asset_id="INF-004", inspection_id="INS-2026-004", read=False, time_label="5h ago"),
        Notification(type="Maintenance deadline approaching", level="Medium", text="MT-104 is due soon.", asset_id="INF-006", read=False, time_label="1d ago"),
        Notification(type="Report generated", level="Informational", text="Report for INS-2026-001 is ready.", asset_id="INF-001", inspection_id="INS-2026-001", read=True, time_label="2d ago"),
        Notification(type="Engineering review required", level="Critical", text="INF-006: urgent review requested. This is not a safety declaration.", asset_id="INF-006", read=True, time_label="3d ago"),
    ]
    db.add_all(seed_notes)
    db.commit()

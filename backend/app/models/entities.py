from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.config import get_settings
from app.database import Base

settings = get_settings()

if settings.is_postgres:
    try:
        from geoalchemy2 import Geometry  # type: ignore
        GEOM_COL_TYPE = Geometry(geometry_type="POINT", srid=4326)
    except Exception:
        GEOM_COL_TYPE = Text
else:
    # WKT representation ("POINT(lng lat)") when running without PostGIS (e.g. SQLite dev/tests)
    GEOM_COL_TYPE = Text


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(180), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(80), nullable=False, index=True)
    department = Column(String(120), default="")
    is_active = Column(Boolean, default=True, nullable=False)
    oauth_provider = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")


class RolePermission(Base):
    __tablename__ = "roles_permissions"

    id = Column(Integer, primary_key=True, index=True)
    role_name = Column(String(80), nullable=False, index=True)
    permission_code = Column(String(100), nullable=False)
    description = Column(String(255), default="")


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_jti = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)
    ip_address = Column(String(64), default="")
    user_agent = Column(String(255), default="")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="sessions")


class Asset(Base):
    __tablename__ = "infrastructure_assets"

    id = Column(String(32), primary_key=True, index=True)
    name = Column(String(180), nullable=False)
    type = Column(String(80), nullable=False, index=True)
    location = Column(String(255), nullable=False)
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)
    geom = Column(GEOM_COL_TYPE, nullable=True)
    year = Column(Integer, nullable=False)
    material = Column(String(120), nullable=False)
    department = Column(String(120), nullable=False)
    frequency = Column(String(40), nullable=False, default="6 months")
    history = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    inspections = relationship("Inspection", back_populates="asset", cascade="all, delete-orphan")
    maintenance_tasks = relationship("MaintenanceTask", back_populates="asset", cascade="all, delete-orphan")
    geo_locations = relationship("GeographicLocation", back_populates="asset", cascade="all, delete-orphan")


class Inspection(Base):
    __tablename__ = "inspections"

    id = Column(String(40), primary_key=True, index=True)
    asset_id = Column(String(32), ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(String(20), nullable=False, index=True)
    inspector = Column(String(120), nullable=False)
    inspector_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(40), nullable=False, default="Assigned", index=True)
    notes = Column(Text, default="")
    px_per_mm = Column(Float, nullable=True)
    severity = Column(String(80), default="—")
    priority = Column(String(80), default="—")
    confidence = Column(Float, nullable=True)
    model_version = Column(String(100), default="classical-cv-0.1 (no trained model)")
    review_status = Column(String(80), default="Pending engineer review")
    reviewed_by = Column(String(120), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    asset = relationship("Asset", back_populates="inspections")
    images = relationship("UploadedImage", back_populates="inspection", cascade="all, delete-orphan")
    analyses = relationship("AnalysisResult", back_populates="inspection", cascade="all, delete-orphan")
    severity_assessments = relationship("SeverityAssessment", back_populates="inspection", cascade="all, delete-orphan")
    reports = relationship("Report", back_populates="inspection", cascade="all, delete-orphan")


class UploadedImage(Base):
    __tablename__ = "uploaded_images"

    id = Column(Integer, primary_key=True, index=True)
    inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_id = Column(String(32), ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename = Column(String(255), nullable=False)
    stored_path = Column(String(500), nullable=False)
    preprocessed_path = Column(String(500), nullable=True)
    overlay_path = Column(String(500), nullable=True)
    mask_path = Column(String(500), nullable=True)
    heatmap_path = Column(String(500), nullable=True)
    content_type = Column(String(80), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    phash = Column(String(64), nullable=False, index=True)
    quality_passed = Column(Boolean, default=True, nullable=False)
    blur_score = Column(Float, nullable=False)
    brightness = Column(Float, nullable=False)
    quality_issues = Column(JSON, default=list, nullable=False)
    calibration_px_per_mm = Column(Float, nullable=True)
    camera_metadata = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    inspection = relationship("Inspection", back_populates="images")
    processing_records = relationship("ImageProcessingRecord", back_populates="image", cascade="all, delete-orphan")


class ImageProcessingRecord(Base):
    __tablename__ = "image_processing_records"

    id = Column(Integer, primary_key=True, index=True)
    image_id = Column(Integer, ForeignKey("uploaded_images.id", ondelete="CASCADE"), nullable=False, index=True)
    pipeline_steps = Column(JSON, default=list, nullable=False)
    shadow_reduced = Column(Boolean, default=False, nullable=False)
    perspective_corrected = Column(Boolean, default=False, nullable=False)
    roi_bbox = Column(JSON, nullable=True)
    tiled = Column(Boolean, default=False, nullable=False)
    tile_count = Column(Integer, default=1, nullable=False)
    processing_ms = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    image = relationship("UploadedImage", back_populates="processing_records")


class AnalysisResult(Base):
    __tablename__ = "analysis_results"

    id = Column(Integer, primary_key=True, index=True)
    inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(Integer, ForeignKey("uploaded_images.id", ondelete="SET NULL"), nullable=True)
    model_version = Column(String(120), nullable=False)
    crack_density_pct = Column(Float, default=0.0, nullable=False)
    calibrated = Column(Boolean, default=False, nullable=False)
    unit = Column(String(10), default="px", nullable=False)
    severity = Column(String(80), nullable=False)
    severity_rationale = Column(JSON, default=list, nullable=False)
    priority = Column(String(80), nullable=False)
    explainability = Column(Boolean, default=False, nullable=False)
    explainability_note = Column(Text, default="")
    disclaimer = Column(Text, nullable=False)
    raw_payload = Column(JSON, default=dict, nullable=False)
    inference_ms = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    inspection = relationship("Inspection", back_populates="analyses")
    detections = relationship("CrackDetectionResult", back_populates="analysis", cascade="all, delete-orphan")
    segmentations = relationship("SegmentationResult", back_populates="analysis", cascade="all, delete-orphan")
    surface_damages = relationship("SurfaceDamageResult", back_populates="analysis", cascade="all, delete-orphan")
    measurements = relationship("CrackMeasurement", back_populates="analysis", cascade="all, delete-orphan")


class CrackDetectionResult(Base):
    __tablename__ = "crack_detection_results"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("analysis_results.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(Integer, ForeignKey("uploaded_images.id", ondelete="SET NULL"), nullable=True)
    crack_index = Column(Integer, nullable=False)
    bbox = Column(JSON, nullable=False)
    confidence = Column(Float, nullable=True)
    detector_model = Column(String(100), nullable=False)
    label = Column(String(80), default="crack", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    analysis = relationship("AnalysisResult", back_populates="detections")
    classifications = relationship("ClassificationResult", back_populates="detection", cascade="all, delete-orphan")


class SegmentationResult(Base):
    __tablename__ = "segmentation_results"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("analysis_results.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(Integer, ForeignKey("uploaded_images.id", ondelete="SET NULL"), nullable=True)
    mask_path = Column(String(500), nullable=True)
    crack_pixel_count = Column(Integer, default=0, nullable=False)
    total_pixel_count = Column(Integer, default=0, nullable=False)
    crack_density_pct = Column(Float, default=0.0, nullable=False)
    model_name = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    analysis = relationship("AnalysisResult", back_populates="segmentations")


class ClassificationResult(Base):
    __tablename__ = "classification_results"

    id = Column(Integer, primary_key=True, index=True)
    crack_detection_id = Column(Integer, ForeignKey("crack_detection_results.id", ondelete="CASCADE"), nullable=False, index=True)
    crack_type = Column(String(80), nullable=False)
    orientation_deg = Column(Float, nullable=False)
    branch_points = Column(Integer, default=0, nullable=False)
    confidence = Column(Float, nullable=True)
    method = Column(String(40), default="geometric_heuristic", nullable=False)
    classifier_model = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    detection = relationship("CrackDetectionResult", back_populates="classifications")


class SurfaceDamageResult(Base):
    __tablename__ = "surface_damage_results"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("analysis_results.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(Integer, ForeignKey("uploaded_images.id", ondelete="SET NULL"), nullable=True)
    category = Column(String(100), nullable=False)
    bbox = Column(JSON, nullable=True)
    confidence = Column(Float, nullable=True)
    method = Column(String(60), default="not_trained_placeholder", nullable=False)
    detector_model = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    analysis = relationship("AnalysisResult", back_populates="surface_damages")


class CrackMeasurement(Base):
    __tablename__ = "crack_measurements"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("analysis_results.id", ondelete="CASCADE"), nullable=False, index=True)
    crack_index = Column(Integer, nullable=False)
    crack_type = Column(String(80), nullable=False)
    length_px = Column(Float, nullable=False)
    avg_width_px = Column(Float, nullable=False)
    max_width_px = Column(Float, nullable=False)
    area_px = Column(Integer, nullable=False)
    orientation_deg = Column(Float, nullable=False)
    branch_points = Column(Integer, default=0, nullable=False)
    calibrated = Column(Boolean, default=False, nullable=False)
    length_mm = Column(Float, nullable=True)
    avg_width_mm = Column(Float, nullable=True)
    max_width_mm = Column(Float, nullable=True)
    area_mm2 = Column(Float, nullable=True)
    uncertainty_note = Column(String(255), default="Uncalibrated pixel measurement")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    analysis = relationship("AnalysisResult", back_populates="measurements")


class SeverityAssessment(Base):
    __tablename__ = "severity_assessments"

    id = Column(Integer, primary_key=True, index=True)
    inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(Integer, ForeignKey("uploaded_images.id", ondelete="SET NULL"), nullable=True)
    severity = Column(String(80), nullable=False)
    priority = Column(String(80), nullable=False)
    rationale = Column(JSON, default=list, nullable=False)
    factors = Column(JSON, default=dict, nullable=False)
    engineering_disclaimer = Column(Text, nullable=False)
    is_provisional = Column(Boolean, default=True, nullable=False)
    model_version = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    inspection = relationship("Inspection", back_populates="severity_assessments")


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    version = Column(String(50), nullable=False, unique=True)
    task_type = Column(String(60), nullable=False)
    framework = Column(String(60), nullable=False)
    architecture = Column(String(100), nullable=False)
    dataset_name = Column(String(120), default="")
    dataset_version = Column(String(60), default="")
    metrics = Column(JSON, default=dict, nullable=False)
    weights_path = Column(String(500), nullable=True)
    weights_available = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=False, nullable=False)
    status = Column(String(50), default="registered", nullable=False)
    notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class GeographicLocation(Base):
    __tablename__ = "geographic_locations"

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(String(32), ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="SET NULL"), nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    geom = Column(GEOM_COL_TYPE, nullable=True)
    region = Column(String(120), default="")
    severity_index = Column(Integer, default=-1, nullable=False)
    recorded_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    asset = relationship("Asset", back_populates="geo_locations")


class HistoricalComparison(Base):
    __tablename__ = "historical_comparisons"

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(String(32), ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    previous_inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False)
    current_inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False)
    alignment_method = Column(String(80), default="ORB_homography")
    alignment_score = Column(Float, nullable=True)
    matched_keypoints = Column(Integer, default=0)
    density_delta_pct = Column(Float, nullable=True)
    length_delta_px = Column(Float, nullable=True)
    width_delta_px = Column(Float, nullable=True)
    severity_change = Column(String(120), nullable=False)
    progression_status = Column(String(80), nullable=False)
    comparison_overlay_path = Column(String(500), nullable=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class MaintenanceTask(Base):
    __tablename__ = "maintenance_tasks"

    id = Column(String(32), primary_key=True, index=True)
    asset_id = Column(String(32), ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, default="")
    priority = Column(String(80), nullable=False)
    status = Column(String(40), default="Open", nullable=False)
    assignee = Column(String(120), default="Unassigned")
    due = Column(String(20), nullable=False)
    follow_up = Column(String(20), nullable=True)
    review = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    asset = relationship("Asset", back_populates="maintenance_tasks")
    work_orders = relationship("WorkOrder", back_populates="task", cascade="all, delete-orphan")


class WorkOrder(Base):
    __tablename__ = "work_orders"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(String(32), ForeignKey("maintenance_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_id = Column(String(32), ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False)
    work_order_code = Column(String(40), unique=True, nullable=False)
    scope_of_work = Column(Text, nullable=False)
    assigned_team = Column(String(120), default="Field Repair Crew")
    estimated_cost = Column(Float, nullable=True)
    status = Column(String(40), default="Issued", nullable=False)
    scheduled_start = Column(String(20), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    task = relationship("MaintenanceTask", back_populates="work_orders")


class Report(Base):
    __tablename__ = "reports"

    id = Column(String(40), primary_key=True, index=True)
    inspection_id = Column(String(40), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_id = Column(String(32), ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=False)
    model_version = Column(String(120), nullable=False)
    summary_json = Column(JSON, default=dict, nullable=False)
    generated_by = Column(String(120), default="system")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    inspection = relationship("Inspection", back_populates="reports")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    target_role = Column(String(80), nullable=True)
    type = Column(String(100), nullable=False)
    level = Column(String(40), nullable=False, default="Informational")
    text = Column(Text, nullable=False)
    asset_id = Column(String(32), nullable=True)
    inspection_id = Column(String(40), nullable=True)
    read = Column(Boolean, default=False, nullable=False)
    time_label = Column(String(40), default="just now")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    user_email = Column(String(180), default="")
    user_role = Column(String(80), default="")
    action = Column(String(120), nullable=False, index=True)
    resource_type = Column(String(80), default="")
    resource_id = Column(String(80), default="")
    details = Column(JSON, default=dict, nullable=False)
    status_code = Column(Integer, default=200, nullable=False)
    ip_address = Column(String(64), default="")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

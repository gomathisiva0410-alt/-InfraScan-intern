# InfraScan – Architecture, Database Schema, API & Cloud Deployment Reference

## 1. Database Schema (PostgreSQL + PostGIS / SQLAlchemy)

All tables are defined in `backend/app/models/entities.py` and initialized via `init_db()`:

- `users`: `id`, `name`, `email` (unique), `hashed_password` (bcrypt), `role`, `department`, `is_active`, `oauth_provider`, timestamps.
- `roles_permissions`: `id`, `role_name`, `permission_code`, `description`.
- `user_sessions`: `id`, `user_id` (FK -> `users`), `token_jti`, `expires_at`, `revoked`, `ip_address`, `user_agent`, `created_at`.
- `infrastructure_assets`: `id` (`INF-001`), `name`, `type`, `location`, `lat`, `lng`, `geom` (`Geometry("POINT", srid=4326)` on PostGIS / WKT on SQLite), `year`, `material`, `department`, `frequency`, `history` (JSON), timestamps.
- `inspections`: `id` (`INS-2026-001`), `asset_id` (FK), `date`, `inspector`, `inspector_id` (FK), `status`, `notes`, `px_per_mm`, `severity`, `priority`, `confidence`, `model_version`, `review_status`, `reviewed_by`, `reviewed_at`, `review_notes`, timestamps.
- `uploaded_images`: `id`, `inspection_id` (FK), `asset_id` (FK), `original_filename`, `stored_path`, `preprocessed_path`, `overlay_path`, `mask_path`, `heatmap_path`, `content_type`, `size_bytes`, `width`, `height`, `sha256_hash`, `phash`, `quality_passed`, `blur_score`, `brightness`, `quality_issues` (JSON), `calibration_px_per_mm`, `camera_metadata` (JSON), `created_at`.
- `image_processing_records`: `id`, `image_id` (FK), `pipeline_steps` (JSON), `shadow_reduced`, `perspective_corrected`, `roi_bbox`, `tiled`, `tile_count`, `processing_ms`, `created_at`.
- `analysis_results`: `id`, `inspection_id` (FK), `image_id` (FK), `model_version`, `crack_density_pct`, `calibrated`, `unit`, `severity`, `severity_rationale`, `priority`, `explainability`, `explainability_note`, `disclaimer`, `raw_payload`, `inference_ms`, `created_at`.
- `crack_detection_results`: `id`, `analysis_id` (FK), `image_id` (FK), `crack_index`, `bbox`, `confidence`, `detector_model`, `label`, `created_at`.
- `segmentation_results`: `id`, `analysis_id` (FK), `image_id` (FK), `mask_path`, `crack_pixel_count`, `total_pixel_count`, `crack_density_pct`, `model_name`, `created_at`.
- `classification_results`: `id`, `crack_detection_id` (FK), `crack_type`, `orientation_deg`, `branch_points`, `confidence`, `method`, `classifier_model`, `created_at`.
- `surface_damage_results`: `id`, `analysis_id` (FK), `image_id` (FK), `category`, `bbox`, `confidence`, `method`, `detector_model`, `created_at`.
- `crack_measurements`: `id`, `analysis_id` (FK), `crack_index`, `crack_type`, `length_px`, `avg_width_px`, `max_width_px`, `area_px`, `orientation_deg`, `branch_points`, `calibrated`, `length_mm`, `avg_width_mm`, `max_width_mm`, `area_mm2`, `uncertainty_note`, `created_at`.
- `severity_assessments`: `id`, `inspection_id` (FK), `image_id` (FK), `severity`, `priority`, `rationale`, `factors`, `engineering_disclaimer`, `is_provisional`, `model_version`, `created_at`.
- `model_versions`: `id`, `name`, `version`, `task_type`, `framework`, `architecture`, `dataset_name`, `dataset_version`, `metrics`, `weights_path`, `weights_available`, `is_active`, `status`, `notes`, `created_at`.
- `geographic_locations`: `id`, `asset_id` (FK), `inspection_id` (FK), `latitude`, `longitude`, `geom`, `region`, `severity_index`, `recorded_at`.
- `historical_comparisons`: `id`, `asset_id` (FK), `previous_inspection_id` (FK), `current_inspection_id` (FK), `alignment_method`, `alignment_score`, `matched_keypoints`, `density_delta_pct`, `length_delta_px`, `width_delta_px`, `severity_change`, `progression_status`, `comparison_overlay_path`, `notes`, `created_at`.
- `maintenance_tasks`: `id` (`MT-101`), `asset_id` (FK), `inspection_id` (FK), `title`, `description`, `priority`, `status`, `assignee`, `due`, `follow_up`, `review`, timestamps.
- `work_orders`: `id`, `task_id` (FK), `asset_id` (FK), `work_order_code`, `scope_of_work`, `assigned_team`, `estimated_cost`, `status`, `scheduled_start`, `completed_at`, `notes`, `created_at`.
- `reports`: `id` (`RPT-2026-001`), `inspection_id` (FK), `asset_id` (FK), `title`, `model_version`, `summary_json`, `generated_by`, `created_at`.
- `notifications`: `id`, `user_id`, `target_role`, `type`, `level`, `text`, `asset_id`, `inspection_id`, `read`, `time_label`, `created_at`.
- `audit_logs`: `id`, `user_id`, `user_email`, `user_role`, `action`, `resource_type`, `resource_id`, `details`, `status_code`, `ip_address`, `created_at`.

---

## 2. REST API Endpoints

### Auth & Users
- `POST /api/auth/login` – Email/password login returning JWT + user profile
- `POST /api/auth/token` – OAuth2 password form token endpoint
- `POST /api/auth/register` – Register user
- `POST /api/auth/logout` – Revoke active JWT session
- `GET /api/auth/me`, `PATCH /api/auth/me` – Profile read/update
- `POST /api/auth/change-password` – Password update
- `GET /api/users`, `PATCH /api/users/{id}/role`, `GET /api/roles`

### Assets & Mapping
- `GET /api/assets`, `GET /api/assets/{id}`, `POST /api/assets`, `PUT /api/assets/{id}`, `DELETE /api/assets/{id}`
- `GET /api/map/geojson`, `GET /api/map/hotspots`, `GET /api/map/routes`

### Inspections, Images & AI Pipeline
- `GET /api/inspections`, `GET /api/inspections/{id}`, `POST /api/inspections`
- `GET /api/inspections/{id}/analysis`, `POST /api/inspections/{id}/analyze`, `POST /api/inspections/{id}/review`
- `POST /api/images/upload` – Validates, preprocesses, runs `app/ai/engine.py`, stores images & DB results
- `GET /api/images/file/{folder}/{filename}`
- `POST /api/ai/quality-check`, `/api/ai/preprocess`, `/api/ai/detect`, `/api/ai/segment`, `/api/ai/classify`, `/api/ai/surface-damage`, `/api/ai/measure`, `/api/ai/severity`

### Historical Analysis, Maintenance, Reports, Notifications, Admin & Models
- `GET /api/history/{asset_id}`, `POST /api/history/compare`
- `GET /api/maintenance/tasks`, `POST /api/maintenance/tasks`, `PATCH /api/maintenance/tasks/{id}`, `DELETE /api/maintenance/tasks/{id}`
- `GET /api/maintenance/work-orders`, `POST /api/maintenance/work-orders`, `PATCH /api/maintenance/work-orders/{id}`
- `GET /api/maintenance/recommendations`
- `GET /api/reports`, `GET /api/reports/{inspection_id}`, `GET /api/reports/{inspection_id}/export?format=pdf|csv|excel|json`
- `GET /api/notifications`, `POST /api/notifications/{target}/read`
- `GET /api/models`, `POST /api/models`, `POST /api/models/{id}/activate`, `GET /api/models/evaluation`
- `GET /api/admin/audit-logs`, `GET /api/admin/health`, `GET /api/dashboard/summary`, `GET /health`

---

## 3. Deep Learning Datasets & Model Weights Guide

1. **SDNET2018** (Classification: ResNet50 / ViT) -> train and export `backend/weights/resnet50_crack.pt`
2. **RDD2022** (Detection: YOLOv8 / YOLO11) -> `python ml/train_models.py --task train-yolo --data-yaml <path>` -> `backend/weights/yolov8_crack.pt`
3. **CrackForest (CFD) / Crack500** (Segmentation: U-Net / SegFormer) -> evaluate baseline via `python ml/train_models.py --task eval-baseline --images-dir <imgs> --masks-dir <masks>`

Until trained weights are supplied in `backend/weights/`, the system transparently runs `classical-cv-0.1 (no trained model)` with `confidence: null`.

---

## 4. Cloud Deployment Guide (AWS / Azure)

Note: Cloud deployment is **documented** below and **not yet deployed** to a live cloud account.

- **Container Registry**: Push `infrascan-backend` and `infrascan-frontend` images built from `backend/Dockerfile` and `frontend/Dockerfile` to Amazon ECR or Azure Container Registry.
- **Database**: Provision Amazon RDS for PostgreSQL or Azure Database for PostgreSQL Flexible Server with the `postgis` extension enabled (`CREATE EXTENSION IF NOT EXISTS postgis;`).
- **Object Storage**: Configure AWS S3 or Azure Blob Storage for uploaded images and generated overlays/reports.
- **Compute**: Deploy containers on AWS ECS Fargate / EKS or Azure Container Apps / AKS, passing `DATABASE_URL`, `SECRET_KEY`, and `CORS_ORIGINS` via secrets manager.

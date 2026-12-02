# InfraScan – AI-Powered Crack & Damage Assessment for Civil Infrastructure

Integrated full-stack web platform combining:
- **Frontend**: React 18, Vite, Tailwind CSS, Chart.js, Leaflet.js (preserved 12 pages + AI/Admin console)
- **Backend**: FastAPI, Pydantic v2, SQLAlchemy 2, JWT + OAuth2 RBAC, ReportLab (PDF), OpenPyXL (Excel)
- **AI & Image Engine**: Integrated `backend/app/ai/engine.py` (classical CV baseline: quality check, denoising/CLAHE, black-hat segmentation, skeletonized geometry, heuristic crack type, rule-based severity/priority) + extended preprocessing, ORB+RANSAC historical alignment, and DL model interfaces (`ml/train_models.py`).
- **Database**: PostgreSQL + PostGIS (via Docker Compose) with zero-config SQLite fallback for local development and automated tests.

---

## Quick Start (Local Development)

### 1. Start the FastAPI Backend
```powershell
cd InfraScan\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
The API seeds the database automatically on first startup (`storage/infrascan.db` unless `DATABASE_URL` points to PostgreSQL/PostGIS).
Swagger UI is available at `http://127.0.0.1:8000/docs`.

### 2. Start the React Frontend
```powershell
cd InfraScan\frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

### 3. Seeded Demo Accounts (password: `demo123`)
| Role | Email | Password |
|---|---|---|
| Civil Engineer | `demo@infrascan.test` / `venkat@infrascan.test` | `demo123` |
| Infrastructure Inspector | `kumar@infrascan.test` | `demo123` |
| Maintenance Engineer | `arun@infrascan.test` | `demo123` |
| Infrastructure Manager | `manager@infrascan.test` | `demo123` |
| Administrator | `admin@infrascan.test` | `demo123` |

---

## Docker Compose (Frontend + FastAPI + PostgreSQL/PostGIS)
```bash
cd InfraScan
docker compose up --build -d
```
- Frontend (Nginx): `http://localhost`
- Backend API: `http://localhost:8000`
- PostgreSQL + PostGIS (`postgis/postgis:16-3.4`): `localhost:5432`

---

## Running Automated Tests
```powershell
cd InfraScan\backend
.\.venv\Scripts\pytest.exe -v
```
Frontend production build verification:
```powershell
cd InfraScan\frontend
npm run build
```

---

## Known Limitations & Engineering Safety
1. **No Trained DL Weights Included**: `engine.py` runs classical computer vision (`classical-cv-0.1`). `confidence` is `null` (displayed as `N/A (classical heuristic)`), and multi-class surface damage returns `[]` until trained YOLO/U-Net/ResNet weights are placed in `backend/weights/`.
2. **Provisional Thresholds**: Rule-based severity thresholds are placeholders and must be validated against relevant civil engineering standards.
3. **Pixel Measurements**: Measurements are in `px` unless a calibrated `px_per_mm` scale factor is provided.
4. **Decision Support Only**: Image-based outputs are never a substitute for qualified engineering safety evaluation.

See [docs/ARCHITECTURE_AND_API.md](docs/ARCHITECTURE_AND_API.md) and [InfraScan_Checklist.md](InfraScan_Checklist.md) for full details.

# InfraScan – PDF requirement vs. current status

Findings: the uploaded ZIP is **frontend only** (React/Vite/Tailwind, 12 pages, all data from `mockApi.js`).
No backend, DB, ML weights, Docker or auth server exist. Legend: DONE / PARTIAL (UI on mock data) / ENGINE (built+tested here, not yet exposed via API) / MISSING

| PDF module | Status | Notes |
|---|---|---|
| 1 Auth, JWT, RBAC (5 roles) | PARTIAL | UI + role menus only; demo login is hardcoded. No JWT, OAuth2, hashing, sessions, audit log |
| 2 Assets & inspections | PARTIAL | CRUD UI on mock arrays; nothing persisted; no compare-inspections |
| 3 Image capture/upload/validation | PARTIAL + ENGINE | UI: format/size check, camera input, crop/rotate. Engine: blur, low-light, resolution, duplicate checks |
| 4 Preprocessing | ENGINE | Denoise, CLAHE, resize. Missing: shadow reduction, perspective correction, tiling, ROI |
| 5 Crack detection (YOLO etc.) | MISSING | Needs trained weights + GPU; none present |
| 6 Segmentation (U-Net etc.) | ENGINE (classical) | Black-hat+morphology baseline, NOT deep learning |
| 7 Crack type classification | ENGINE (heuristic) | Orientation/branching rules, not a trained classifier |
| 8 Surface damage (spalling, corrosion...) | MISSING | Needs multi-class model + labeled data |
| 9 Geometry/measurement | ENGINE | Length, width, area, orientation, branching, density; mm only when scale supplied |
| 10 Severity | ENGINE (rule-based) | Placeholder thresholds; must be validated vs. standards |
| 11 Advanced DL / 13 Training & eval / 21 Model mgmt | MISSING | No training code, metrics, MLflow, versioning |
| 12 Explainable AI (Grad-CAM) | MISSING | Needs a trained CNN |
| 14 Damage mapping | PARTIAL | Leaflet map UI on mock data; no PostGIS/GeoJSON API, heatmap or routes |
| 15 Progression analysis | MISSING | History page only lists records; no image alignment/comparison |
| 16 Maintenance prioritization | PARTIAL + ENGINE | Task UI on mock; priority rule in engine |
| 17 Dashboards | PARTIAL | Role dashboards on mock data |
| 18 Analysis screen | PARTIAL | Uses CrackSvg placeholders, not real images/masks |
| 19 Reports + PDF/CSV/Excel/JSON export | PARTIAL | List UI; no generation (reportlab/openpyxl available for backend) |
| 20 Notifications | PARTIAL | UI on mock |
| 22 Docker, tests, deployment, docs | MISSING | |

Known integration mismatch: `Results.jsx` does `Math.round(c.confidence*100)`; the engine returns `confidence: null` (no calibrated model), so that line must handle null.

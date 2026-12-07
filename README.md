# GramLens
### Rural Development Intelligence & Planning Platform

GramLens is a GIS-powered rural infrastructure assessment and development planning platform built for Indian district, block, and Gram Panchayat planners. It moves beyond binary asset checklists to evaluate facility condition, capacity, road-network accessibility, population demand, infrastructure gaps, and evidence-backed investment planning.

---

## The Problem

Rural infrastructure decisions often rely on incomplete asset counts that hide critical service deficits:

- **Existence does not equal adequacy:** A facility may be listed on paper while being non-operational, structurally poor, or under-staffed.
- **Spatial isolation:** Settlements may remain underserved when nearby facilities are unreachable due to road gaps, seasonal barriers, or distance.
- **Evidence blind spots:** Missing survey data is frequently treated as absence of need—or worse, masked by fabricated estimates.
- **Fragmented planning:** Geographic, demographic, and sectoral facility records rarely connect cleanly to budget prioritization and multi-year execution tracking.

---

## Key Capabilities

- **Geographic Intelligence & Village Mapping:** Multi-level administrative hierarchy (`state`, `district`, `block`, `gram_panchayat`, `village`) with PostGIS geometry storage, LGD string-code validation, GeoJSON/Shapefile/GeoPackage ingestion, and interactive MapLibre GL JS exploration.
- **Infrastructure Data Management:** Extensible 10-domain public-service taxonomy separating asset existence, operational status, physical condition, capacity metrics, provenance, verification sign-off, and change history.
- **Village Assessment & Profiling:** Structured condition/readiness checklists with maker-checker review, population demand tracking, epistemic confidence scoring, and 7-section village and regional rollups.
- **GIS Accessibility & Connectivity Analysis:** Road-network topology diagnostics, shortest-path distance and seasonal (`dry` / `monsoon`) travel-time modeling (`walking`, `cycling`, `motorized`), facility service-area catchments, and E2SFCA coverage scoring.
- **Infrastructure Gap Detection:** Multi-factor gap evaluation distinguishing `confirmed_gap`, `suspected_gap`, `insufficient_data`, `not_assessed`, and `no_identified_gap` without treating missing data as zero need.
- **Development Recommendations & Impact Simulation:** Upgrade-before-greenfield intervention ranking with mutual-exclusion grouping, 10-point traceability, and non-destructive counterfactual impact comparisons.
- **Budget Planning & Development Roadmaps:** Portfolio optimization under budget ceilings and multi-year priority/dependency scheduling with conflict detection. Optimization and scheduling strictly require verified unit-cost norms and planner-supplied durations; uncosted items remain explicitly excluded.
- **Monitoring & Reporting:** Scoped district/regional monitoring summaries and Excel (`.xlsx`) / PDF exports generated strictly from persisted database records.
- **Role-Based Workspaces & Public Demo:** Multi-tenant organization and region scoping with Supabase JWT/JWKS authentication, MFA-gated Platform Owner controls, and a server-enforced read-only `public_demo` workspace.

---

## How It Works

1. **Ingest:** Import administrative boundaries, road networks, population baselines, and facility inventories with source provenance.
2. **Profile:** Evaluate facility condition, readiness, and village-level capacity-vs-demand ratios with confidence scoring.
3. **Analyze Connectivity:** Model road-network travel times, disconnected settlements, and service-area catchments in PostGIS.
4. **Detect Gaps:** Classify service deficits across sectors while surfacing incomplete or outdated evidence transparently.
5. **Recommend & Simulate:** Generate ranked upgrade or greenfield candidates and compare counterfactual coverage outcomes.
6. **Plan, Monitor & Report:** Optimize costed portfolios, build multi-year roadmaps, track verified implementation progress, and export structured reports.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui, TanStack Query, React Router, MapLibre GL JS |
| **Backend** | Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Pydantic, GeoPandas, Shapely, PyProj, OpenPyXL, ReportLab |
| **Database** | PostgreSQL 16 + PostGIS 3.4 |
| **Authentication** | Supabase Auth (JWT / JWKS asymmetric verification) + PostgreSQL RBAC |
| **Testing & Tooling** | Pytest, Ruff, Vitest, React Testing Library, Playwright, ESLint, Docker |

---

## Project Structure

```text
GramLens/
├── backend/                        # FastAPI API, domain engines, Alembic migrations, scripts & tests
│   ├── alembic/                    # Database schema migrations
│   ├── app/                        # Modular monolith (API routes, auth, geo, infra, analytics, reporting)
│   ├── scripts/                    # Khordha pilot importer and schema-parity verification utilities
│   ├── tests/                      # Pytest unit and integration suite
│   ├── Dockerfile                  # Backend production container definition
│   └── requirements.txt            # Python dependencies
├── frontend/                       # React + TypeScript + Vite + MapLibre web application
│   ├── public/                     # Static assets
│   ├── src/                        # UI components, workspaces, services, routing & state
│   ├── tests/                      # Vitest component and page tests
│   ├── e2e/                        # Playwright end-to-end test suite
│   ├── Dockerfile                  # Multi-stage Nginx static container definition
│   └── nginx.conf                  # SPA routing and security headers for Nginx
├── data/khordha_pilot/             # Curated Khordha district pilot datasets and duplicate-road index
├── docker-compose.yml              # Local PostgreSQL + PostGIS service
├── docker-compose.validation.yml   # Isolated validation PostgreSQL + PostGIS service
├── docker-compose.prod.yml         # Full-stack production container template
└── .env.example                    # Root Docker database environment template
```

---

## Getting Started

### Prerequisites

- Python 3.12+
- Node.js 20+ and npm
- Docker and Docker Compose (for local PostgreSQL + PostGIS)

### 1. Configure Environment Files

Copy the example templates and populate local values (never commit `.env` files):

```powershell
Copy-Item .env.example .env
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

Set a local `POSTGRES_PASSWORD` in `.env` and matching `DATABASE_URL` in `backend/.env` (for example, `postgresql+psycopg://gramlens:<password>@localhost:5433/gramlens`). Configure `SUPABASE_URL` in `backend/.env` and `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` in `frontend/.env` for authentication (or enable local development OIDC in `backend/.env` when `APP_ENV=development`).

### 2. Start PostgreSQL + PostGIS

```powershell
docker compose up -d postgres
```

### 3. Backend Setup, Migrations & Server

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API health check: `http://127.0.0.1:8000/api/v1/health`

### 4. Frontend Setup & Development Server

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Application URL: `http://127.0.0.1:5173`

### 5. Running Tests

```powershell
# Backend lint and unit/integration tests
Set-Location backend
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m pytest

# Frontend typecheck, lint, unit tests, and production build
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run test
npm --prefix frontend run build
```

> Database integration tests require `GRAMLENS_TEST_DATABASE_URL` to point to a local disposable `gramlens_validation_*` database.

---

## Khordha Pilot Dataset

Khordha district, Odisha (`LGD 386`) serves as the initial pilot geography, with normalized datasets stored under `data/khordha_pilot/` covering `96` administrative entities (state, district, 5 blocks, 5 pilot Gram Panchayats, and 84 villages), `83` village population records, `31` OpenStreetMap facilities, and `920` O-RAMS/OSM road segments.

**Known data-quality limitations:**

- Baseline population observations are from the **2011 Census** and are flagged as outdated.
- **31 OSM facilities** remain unverified by field inspection, and **60 DHH health facilities** remain staged without verified GPS coordinates.
- Road topology across the pilot extracts is fragmented, requiring further field validation for disconnected settlements.
- **No verified unit-cost norms** (e.g., state Schedule of Rates) are bundled, which constrains real-world budget optimization until official cost norms are configured.

---

## Analytical Approach and Limitations

- **Deterministic & Rule-Based:** Spatial joins, routing, gap classification, and priority scoring use PostGIS geometry operations and transparent rule-based logic rather than opaque black-box scoring.
- **No Trained ML or LLM:** No machine-learning model is currently trained or claimed (`not_trained`), and no LLM-powered analyst is used; automated summaries are strictly deterministic queries over persisted records.
- **Bounded Budget Optimization:** Unconstrained selection uses exact deterministic selection, while constrained multi-sector/village planning uses a bounded deterministic heuristic rather than MILP. Interventions lacking verified cost norms or source-backed durations are explicitly surfaced as unscheduled rather than estimated with fabricated numbers.

---

## Developers

- **Ishan Kumar Yadav** — Backend Developer
- **Ayushi Kesarwani** — Frontend Developer

---

## Deployment Status

GramLens has been verified locally and includes container and deployment templates ([backend/Dockerfile](backend/Dockerfile), [frontend/Dockerfile](frontend/Dockerfile), [docker-compose.prod.yml](docker-compose.prod.yml)), targeting a Vercel frontend, Render backend, and managed PostgreSQL + PostGIS deployment. Live staging and production deployments have not yet been completed.

# GramLens — Rural Development Intelligence & Planning Platform

## Git and Collaboration Policy

- Backend commits: `Ishan <ishan.ky99@gmail.com>`
- Frontend commits: `Ayushi Kesarwani <kesarwaniayushi981@gmail.com>` (`@ayu-savi`)
- Both developers use the single local GramLens project and the single repository `Ishan-0707/GramLens`.
- Ishan performs pushes for backend work and Ayushi performs pushes for frontend work after reviewing completed changes; push actions must not alter commit authorship.
- Local audits, redesign proposals, issue registers, progress reports, and internal `docs/` planning notes remain local-only and excluded from the repository.
- Do not rewrite existing history, amend commits, force-push, or change the remote.

> **Verified implementation status:** Phases 0–9 and Phase 10 engineering deliverables are implemented and verified against a separate local disposable PostGIS validation database (`gramlens_validation_*`) at Alembic head `0016_dev_roadmap_projects` (`0` application-schema diffs via `backend/scripts/verify_schema_parity.py`). Phase 9 provides deterministic unconstrained selection, a bounded deterministic constrained heuristic (not MILP), persisted plan snapshots and `development_plan_projects` schedule/progress records, draft updates, maker-checker review, multi-year priority & dependency roadmap scheduling (`/app/modules/development-roadmap`) with conflict detection and provenance-checked implementation progress, and schedule-horizon comparison, without within-duration annual cost phasing or financial ERP/expenditure accounting. Phase 10 provides scoped monitoring, historical assessments, dynamic regional/village reporting, Excel/PDF exports, read-only `public_demo`, MFA-gated Platform Owner controls, `TRUSTED_PROXY_IPS`, and container templates; live staging/production deployment is not yet completed and awaits hosted infrastructure, Supabase, and backup provisioning. No ML models are trained (`not_trained`), no LLM analyst is used, and real Khordha budget optimization remains `insufficient_cost_data` without verified unit cost norms. The Khordha pilot import restores 96 geographic entities and 83 Census 2011 observations (37,388 people and 7,864 households); reconciliation totals remain distinct.

**GramLens** is an intelligent, GIS-powered rural development assessment and planning platform designed for Indian district, block, and Gram Panchayat planners. It moves beyond binary "asset existence" checklists to evaluate facility condition, operational capacity, road-network accessibility, population demand, underserved habitations, infrastructure gaps, investment alternatives, budget-constrained optimization, and post-approval execution monitoring.

---

## Implementation & Local Development Setup

The full-stack application includes Supabase Auth JWT/JWKS verification (plus opt-in local dev OIDC), Platform Owner, scoped government and read-only public-demo access levels, PostGIS geography, ingestion, infrastructure, assessment, accessibility, gap, recommendation, counterfactual, budget-planning, multi-year development roadmap scheduling & execution tracking, monitoring, and Excel/PDF reporting workflows. Migrations through `0016_dev_roadmap_projects` are verified cleanly from scratch with `0` application-schema diffs (`scripts/verify_schema_parity.py`). Phase 9 supports deterministic constrained allocation, multi-year priority & dependency scheduling, conflict detection, and verified implementation progress tracking without MILP, within-duration cost phasing, or financial ERP accounting. Phase 10 engineering is complete; production deployment remains blocked on external operator infrastructure and Supabase identity provisioning.

```text
GramLens/
├── backend/                  # Python + FastAPI modular monolith + Alembic + Pytest
│   ├── alembic/              # Migrations: 0001_phase1_foundation.py .. 0016_development_roadmap_projects.py
│   ├── app/
│   │   ├── api/v1/routes/    # Health, auth/admin, domain APIs, intelligence, monitoring, reporting
│   │   ├── core/             # Config (incl. TRUSTED_PROXY_IPS), JSON logging, rate limiting, security
│   │   ├── db/               # SQLAlchemy 2.x engine, session, PostGIS health checks
│   │   ├── models/           # Auth/RBAC + Geo + Infra + Assessment + Accessibility + Gaps + Recommendations/Planning ORM models
│   │   ├── modules/          # auth, geo, infrastructure, assessment, GIS, gaps, recommendations, monitoring, reporting
│   │   ├── schemas/          # Pydantic envelopes & health schemas
│   │   └── services/         # Health & system status service layer
│   ├── scripts/              # Khordha pilot importer & verify_schema_parity.py
│   ├── Dockerfile            # Production Python 3.12 non-root API image template
│   └── tests/                # Pytest unit, schema-parity, JWKS/JWT, RBAC, Phase 3-10 API & export tests
├── frontend/                 # React + Vite + TS + Tailwind + shadcn/ui + MapLibre GL JS + Vitest + Playwright
│   ├── src/
│   │   ├── app/              # Root App + QueryClient + ErrorBoundary
│   │   ├── components/       # ui/ primitives, shared/ states & DevelopmentTeamSection, layout/ AppShell & nav
│   │   ├── contexts/         # Supabase AuthProvider & auth-context hook
│   │   ├── features/         # LandingPage, auth/*, admin/*, geo/*, infrastructure/*, assessment/*, accessibility/*, gaps/*, recommendations/*, planning/*, monitoring/*, reporting/*, about/*, DashboardPage
│   │   ├── hooks/            # TanStack Query health hooks & toast state
│   │   ├── lib/              # Supabase Auth SDK client (fail-closed if env missing)
│   │   ├── routes/           # React Router + ProtectedRoute guards
│   │   ├── services/         # Typed fetch client + domain service clients
│   │   ├── styles/           # Design system CSS variables & typography tokens
│   │   └── types/            # API & navigation TypeScript contracts
│   ├── tests/                # Vitest + React Testing Library suite
│   ├── e2e/                  # Playwright end-to-end tests + ephemeral E2E OIDC/JWKS server
│   ├── Dockerfile            # Multi-stage Nginx static production container template
│   └── nginx.conf            # SPA routing & security headers config
├── data/khordha_pilot/       # Approved Khordha processed pilot datasets & road duplicate list
├── docker-compose.yml        # Local PostgreSQL 16 + PostGIS 3.4 container (port 5433)
├── docker-compose.validation.yml # Isolated disposable validation PostgreSQL + PostGIS (port 55439)
└── docker-compose.prod.yml   # Reference production container stack (requires external secrets/env)
```

### Local Setup & Execution Commands

1. **Environment Files:**
   ```powershell
   Copy-Item .env.example .env
   Copy-Item backend\.env.example backend\.env
   Copy-Item frontend\.env.example frontend\.env
   ```
2. **Start PostgreSQL + PostGIS (Docker):**
   ```powershell
   docker-compose up -d postgres
   ```
3. **Backend Setup, Migrations & Server (`http://127.0.0.1:8000`):**
   ```powershell
   python -m venv backend\.venv
   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   Set-Location backend
   .venv\Scripts\python.exe -m alembic upgrade head
   .venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
   - OpenAPI Docs: `http://127.0.0.1:8000/docs`
4. **Frontend Setup & Dev Server (`http://127.0.0.1:5173`):**
   ```powershell
   npm --prefix frontend install
   npm --prefix frontend run dev
   ```
5. **Automated Tests:**
   ```powershell
   # Backend lint & unit tests
   Set-Location backend
   .venv\Scripts\python.exe -m ruff check app tests
   .venv\Scripts\python.exe -m pytest

   # Database integration tests require GRAMLENS_TEST_DATABASE_URL to point to a
   # separate local gramlens_validation_* database; the protected gramlens DB is rejected.

   # Frontend checks & unit/component tests
   npm --prefix frontend run typecheck
   npm --prefix frontend run lint
   npm --prefix frontend run test
   npm --prefix frontend run build
   ```

> **Development Auth & Known Limitations:**
> - **Local Development Account Access:** When `APP_ENV=development` and `DEV_LOCAL_AUTH_ENABLED=true`, FastAPI mounts an opt-in local-only GoTrue-compatible OIDC/JWKS endpoint (`/dev-oidc/auth/v1/*`) issuing asymmetric `RS256` JWTs without bypassing JWKS verification or PostgreSQL RBAC. Production and staging environments (`APP_ENV != development`) disable this router and fail closed unless real cloud Supabase credentials are configured.
> - Optional MapLibre basemap tiles are configured via `VITE_MAP_STYLE_URL`, `VITE_MAP_BASEMAP_NAME`, and `VITE_MAP_BASEMAP_ATTRIBUTION`; when unset, MapLibre renders PostGIS boundary, facility, road, route, and service-area vectors on an offline cartographic canvas without contacting unauthorized external tile servers.
> - **Khordha pilot (`LGD 386`, Odisha `21`):** Run `python scripts/khordha_pilot.py validate`, `import`, and `verify` (from `backend/`) only against a local disposable `gramlens_validation_*` database. It preserves 96 geographic entities, 83 population observations (37,388 people / 7,864 households), 920 accepted roads, 31 unverified OSM facilities, 60 staged DHH rows, and 326 separately retained road duplicate candidates. The 42,741 / 8,889 reconciliation total is not the imported database total. The importer refuses the protected `gramlens` database and remote/unapproved targets.

---

## Phase 0 Governance & Approved Stack Summary

1. **Formally Approved Core Stack:**
   - **Frontend:** React, Vite, TypeScript, Tailwind CSS, `shadcn/ui`
   - **Mapping:** MapLibre GL JS (reserved for Phase 3+)
   - **Backend:** Python, FastAPI (Modular Monolith Architecture)
   - **Database:** PostgreSQL + PostGIS
   - **Authentication:** **Supabase Auth — APPROVED** (full implementation in Phase 2; FastAPI enforces all application authorization)
   - **Pilot Strategy:** One-district Khordha pilot (`LGD 386`) with existing normalized sources and a reproducible isolated import; production/source-of-truth data onboarding requires explicit approval.
2. **Hosting & Budget Policy:** **FREE / LOW-COST FIRST** staged hosting strategy with a **FLEXIBLE BUDGET** governed by measurable requirements and explicit owner approval prior to any paid commitment.
3. **Current implementation gate:** Phase 9 (Budget Optimization & Multi-Year Development Roadmap) and Phase 10 engineering deliverables and schema-parity verification (`0` application diffs) are complete locally, while financial ERP/disbursement accounting and live staging/production deployment are not yet completed and await hosted operator infrastructure, Supabase identity provisioning, and backup/monitoring setup.

---

## Development Team

- **Ishan Kumar Yadav** — Developer
- **Ayushi Kesarwani** — Developer

---

## Project Decision Register & Phase 1 Readiness

| Decision | Status | Required Before |
| :--- | :--- | :--- |
| **Supabase Auth** | **Approved** | Phase 1 |
| **Core technology stack** | **Approved** | Phase 1 |
| **Pilot district** (`Khordha, Odisha, India`) | **Selected; normalized inputs restore into isolated validation DB** | Production/source-of-truth data onboarding |
| **Deployment architecture** (`Vercel` frontend, `Render` backend, managed `PostgreSQL + PostGIS`) | **Not yet deployed** *(target stack selected; awaiting hosted provisioning)* | Live staging / production launch |
| **Production budget** (`FLEXIBLE BUDGET` policy) | **Flexible** | Production deployment |
| **Routing engine** (`pgRouting-Aligned PostGIS Graph Engine` vs. `Valhalla`) | **Selected: Option A (`pgRouting`-aligned PostGIS Graph Engine)** | Phase 6 *(Implemented)* |
| **Policy norm configuration** (IPHS/RTE/PMGSY/JJM baselines) | **Configurable defaults** | Relevant analytical phases |

### Current implementation and deployment gates
- **Phase 1 — Application Foundation & Design System** is **COMPLETED**.
- **Phase 2 — Authentication, Users & Administrative Workspaces** is **COMPLETED** and verified at the Midway Security Checkpoint (CLI single-use super-admin bootstrap, cross-org isolation hardening, application-layer append-only `/admin/audit-logs`, plus opt-in local-dev OIDC access `DEV_LOCAL_AUTH_ENABLED=true`).
- **Phase 3 — Geographic Intelligence & Village Mapping (Generic Architecture)** is **COMPLETED** (`0003_phase3_geo_intel`, LGD validation, GeoJSON/Shapefile/GeoPackage ingestion, MapLibre GL JS Explorer).
- **Phase 4 — Infrastructure & Public-Service Data Management** is **COMPLETED** (`0004_phase4_infra`, 10 seeded infrastructure taxonomy domains + extensible custom categories/types, separated status/condition/capacity/coverage/provenance/verification/history, CSV/XLSX/GeoJSON staged ingestion + idempotent commit, Infrastructure Workspace UI, and MapLibre facility markers).
- **Phase 5 — Infrastructure Assessment & Village Profiling** is **COMPLETED** (`0005_phase5_assessment`, versioned `v1.0-phase5` methodology, condition/readiness/epistemic confidence scoring, maker-checker inspections, population demand ratios, 7-section village profiles, regional rollups, Khordha LGD `386` audit).
- **Phase 6 — GIS Accessibility & Connectivity Analysis** is **COMPLETED** (`0006_phase6_accessibility`, Option A `pgRouting`-aligned PostGIS topological graph engine, dry/monsoon travel time, service-area polygons, E2SFCA, MapLibre overlays, Khordha GIS source audit, and verified local dev owner account).
- **Phase 7 — Infrastructure Gap Detection & Intelligence Engine** is **COMPLETED** (`0007_phase7_gaps`, multi-factor gap classification, explicit `confirmed_gap` / `suspected_gap` / `insufficient_data` / `not_assessed` / `no_identified_gap` epistemic states, configurable `v1.0-phase7-plain` / `hilly` norm profiles, GP/Block/District rollups, full explainability, Gap Intelligence workspace + MapLibre severity overlay, and Developers section).
- **Phase 8 — Development Recommendations & Impact Simulation** is **COMPLETED** (`0008_phase8_recommendations`; cost and evidence uncertainty remain explicit).
- **Phase 9 — Budget Optimization & Development Planning** is **COMPLETED** (`0011_persisted_development_plans.py` through `0016_development_roadmap_projects.py`, Alembic head `0016_dev_roadmap_projects`; unconstrained + deterministic constrained heuristic selection, draft creation & `PATCH` update, plan comparison with item diffs, maker-checker approval, and source-backed annual scheduling). It is intentionally bounded (not MILP) without within-year cost phasing or post-approval expenditure tracking.
- **Phase 10 — Monitoring, Reporting, Demo & Release Readiness**: engineering deliverables (scoped monitoring, dynamic reporting, PDF/Excel exports, read-only `public_demo`, MFA-gated Platform Owner controls, `TRUSTED_PROXY_IPS`, `0`-app-diff schema parity, container templates, and runbooks) are complete and locally verified; live deployment remains blocked on external operator infrastructure/Supabase/backup prerequisites.
- **Pilot data safety:** never reset or overwrite the protected `gramlens` database. Run imports and database integration tests only against a separate local disposable `gramlens_validation_*` database.

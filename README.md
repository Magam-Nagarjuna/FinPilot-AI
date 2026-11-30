# FinPilot AI — Agentic Financial Intelligence Platform

An AI-powered personal finance management platform combining full-stack financial management, Gemini-powered financial intelligence, LangGraph agentic workflows, and machine learning-based predictive analytics.

> **Original Attribution Notice**: Reconstructed and substantially extended from the original [ActionMate](https://github.com/renviiisjay/actionmate-ai) prototype by **Renvi Vemuri**. See [Original Repository Attribution and Permissions](#original-repository-attribution-and-permissions) before redistributing.

---

## Table of Contents

- [Project Overview](#project-overview)
- [Problem Statement](#problem-statement)
- [Implemented Features](#implemented-features)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [Agentic AI Workflow](#agentic-ai-workflow)
- [Authentication and Refresh Token Flow](#authentication-and-refresh-token-flow)
- [Machine Learning Pipeline](#machine-learning-pipeline)
- [Database Architecture](#database-architecture)
- [Security Mechanisms](#security-mechanisms)
- [REST API Overview](#rest-api-overview)
- [Screenshots](#screenshots)
- [Project Folder Structure](#project-folder-structure)
- [Local Installation (Windows PowerShell)](#local-installation-windows-powershell)
- [Docker Deployment](#docker-deployment)
- [Environment Variable Configuration](#environment-variable-configuration)
- [Database Backup and Restoration](#database-backup-and-restoration)
- [Testing and Code Coverage](#testing-and-code-coverage)
- [Performance Optimization Results](#performance-optimization-results)
- [Known Limitations](#known-limitations)
- [Original Repository Attribution and Permissions](#original-repository-attribution-and-permissions)

---

## Project Overview

FinPilot AI is a full-stack personal finance and decision-support platform engineered around three strict principles:

1. **Authoritative Ledger Math**: Account balances, transactions, cashflow totals, and savings goal deposits are computed deterministically in PostgreSQL using `Decimal` arithmetic (`NUMERIC(14, 2)`), atomic database transactions, and row-level concurrency locks (`SELECT ... FOR UPDATE`).
2. **Grounded AI Intelligence**: External LLM responses (Google Gemini via `google-genai`) receive sanitized, user-scoped financial summaries rather than raw credentials or PII, and generated monetary claims are checked against PostgreSQL totals before storage or rendering.
3. **Human-in-the-Loop (HITL) Safety**: Multi-step optimization plans orchestrated by LangGraph pause at an explicit PostgreSQL-checkpointed interrupt before any plan step is approved, executed, revised, or dismissed, and external bank/subscription operations never trigger automatic debits.

---

## Problem Statement

Most personal finance tools either offer static transaction tables without forward-looking intelligence or embed unconstrained LLM chatbots that risk fabricating balances, leaking private financial records, or triggering unsafe automated actions. FinPilot AI addresses this gap by combining an ACID-compliant PostgreSQL financial ledger, per-user Scikit-learn predictive analytics, an input-sanitized Gemini Copilot, and a checkpointed LangGraph Action Agent gated by mandatory user confirmation.

---

## Implemented Features

### Verified Core & Analytics Features

- **Financial Account Management**: Create, update, list, and delete `bank`, `upi`, `savings`, and `cash` accounts (`financial_accounts`) with non-negative balance enforcement, optimistic versioning, and deletion protection when financial history exists.
- **Income and Expense Tracking**: Full transaction CRUD (`transactions`) with search, debounced frontend filtering, date-range/category/type/account/anomaly filters, pagination, sorting, atomic balance reconciliation on create/update/delete, overdraft prevention, and protection for transactions linked to savings goal contributions.
- **Interactive Financial Dashboard**: Live net balance, monthly inflows/outflows, savings rate, emergency reserve runway (days), 6-month Cashflow Trajectory area chart, and Category Breakdown donut chart rendered with Recharts.
- **Savings Goal Management**: Multi-goal tracking (`savings_goals`) with atomic contributions (`goal_contributions`) supporting `Idempotency-Key` deduplication and contribution history audits.
- **Smart Financial Alerts**: User-scoped notifications (`alerts`) for anomalies, budget burn, and recurring bill reminders with unread-only filtering and duplicate suppression.
- **JWT Authentication and Refresh Token Rotation**: Salted `scrypt` password hashing, short-lived JWT access tokens (`15 min`), `HttpOnly` refresh cookies with rotation and reuse detection, CSRF origin validation, logout `jti` denylisting (`revoked_tokens`), password-change `token_version` invalidation, and PostgreSQL-backed rate limiting (`rate_limit_buckets`).
- **Gemini AI Financial Copilot**: Persistent multi-turn sessions (`chat_sessions`, `chat_messages`) backed by `google-genai`, structured Pydantic validation, prompt-injection sanitization, unverified INR prose scrubbing, and authoritative fallback data cards.
- **LangGraph Agentic Financial Action Agent**: Durable `StateGraph` (`backend/app/agents/`) with `PostgresSaver` checkpointing, allowlisted read tools, mathematical validation, policy checks, mandatory HITL approval interrupts, and idempotent resumption (`/approve`, `/reject`, `/revise`, `/cancel`). *(Requires external Gemini API availability to synthesize new LLM plans.)*
- **Machine Learning & Predictive Analytics (`backend/app/ml/`)**:
  - **Isolation Forest Anomaly Detection**: Per-user `StandardScaler` + `IsolationForest` trained when `>= ML_MIN_TRAINING_TRANSACTIONS` (`50`), with transparent rule-based fallback below threshold.
  - **Ridge Regression Expense Forecasting**: Multi-month (`1–6` months) expense and savings forecasting combining Scikit-learn `Ridge` regression with seasonal/weighted trend baselines when sufficient monthly history exists (`>= 6` months).
  - **K-Means Spending Clustering**: Silhouette-scored `KMeans` segmentation (`k <= 4`) with descriptive fallback when fewer than 15 distinct expenses exist.
  - **Recurring Expense Detection**: Interval and coefficient-of-variation analysis across weekly, biweekly, monthly, and quarterly expenses.
  - **Intelligent Budget Recommendations**: Grounded category budget allocations separating essential vs. discretionary categories.
  - **Savings Goal Projections**: Required monthly savings pace and shortfall detection.
  - **Financial Wellness Score**: Explainable `0–100` cashflow indicator (explicitly labelled advisory, not an official credit/CIBIL score).
  - **Signed Disk Artifacts**: Per-user `joblib` artifacts in `.ml_cache/` verified via HMAC-SHA256 before deserialization and cached in a bounded LRU memory cache (`32` users).
- **Dockerized Application Deployment**: Multi-stage non-root backend and Nginx frontend images orchestrated via `docker-compose.prod.yml` with an advisory-locked migration container (`app.db.migrate`).

> **Provider Availability Note**: Gemini Copilot and LangGraph plan generation depend on external `generativelanguage.googleapis.com` availability and API key quota. During live verification under Phase 11–13, `gemini-3.6-flash` succeeded in LangGraph integration tests and browser E2E Copilot checks at certain times, while hitting upstream `503`/`504` timeouts and `429` rate-limit responses in other probes. All deterministic ledger, auth, ML fallback, and HITL checkpoint mechanisms function independently without live Gemini access.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, TypeScript 6, Vite 8, Tailwind CSS v4, Recharts 3, Lucide React, `canvas-confetti` |
| **Backend API** | Python 3.14, FastAPI, Uvicorn, Pydantic v2, PyJWT (`HS256` + `scrypt`), `httpx` |
| **Database & Migrations** | PostgreSQL 16 (`postgres:16-alpine`), SQLAlchemy 2.0 (asyncpg + psycopg3), Alembic |
| **Agentic & LLM** | LangGraph 1.x, `langgraph-checkpoint-postgres`, `psycopg_pool`, Google Gen AI SDK (`google-genai`) |
| **Machine Learning** | NumPy, Pandas, Scikit-learn (`IsolationForest`, `Ridge`, `KMeans`, `StandardScaler`), Joblib |
| **Containers & Proxy** | Docker Multi-stage builds (`python:3.14-slim`, `node:24-alpine`, `nginxinc/nginx-unprivileged:1.27-alpine`) |
| **Verification Tooling** | `pytest`, `pytest-asyncio`, `pytest-cov`, `pip-audit`, Node built-in `node --test`, `oxlint`, Playwright |

---

## System Architecture

```mermaid
flowchart LR
    U["Browser SPA (React 19 + Vite)"] -->|"HTTPS / HTTP :8080"| NX["Nginx Unprivileged Reverse Proxy"]
    NX -->|"Static Assets & SPA Fallback"| DIST["/usr/share/nginx/html"]
    NX -->|"Proxy /api/v1/* + X-Real-IP"| API["FastAPI + Uvicorn (Port 8000)"]

    subgraph Backend["FastAPI Application Layer (backend/app)"]
        MW["Middleware: RequestTelemetry, SecurityHeaders, CORS, 1MiB Limit"]
        AUTH["Auth & Security: JWT, Refresh Rotation, CSRF Check, PG Rate Limiter"]
        FIN["Financial Services: Accounts, Transactions, Goals, Dashboard, Alerts"]
        COP["Copilot Orchestrator: Context Builder + Grounding Scrubber"]
        AGT["LangGraph Action Agent (StateGraph + Policies + HITL)"]
        ML["MLModelManager: Anomaly, Forecast, Clustering, Health Score"]
    end

    API --> MW --> AUTH
    MW --> FIN
    MW --> COP
    MW --> AGT
    MW --> ML

    AUTH -->|"AsyncPG Pool"| PG[("PostgreSQL 16 (finpilot_internal)")]
    FIN -->|"ACID + FOR UPDATE"| PG
    COP -->|"Sessions & Messages"| PG
    AGT -->|"PostgresSaver Checkpoints"| PG
    ML -->|"Read Ledger + Alerts"| PG
    ML -->|"HMAC-SHA256 .joblib"| CACHE[("Persistent ML Cache (.ml_cache)")]
    COP -->|"Sanitized Prompt + Schema"| GEM["Google Gemini API (Backend Only)"]
    AGT -->|"Structured Plan Draft"| GEM
```

---

## Agentic AI Workflow

The LangGraph workflow in [graph.py](file:///C:/Users/jaswa/Downloads/Dev/FINPILOT-AI/backend/app/agents/graph.py), [nodes.py](file:///C:/Users/jaswa/Downloads/Dev/FINPILOT-AI/backend/app/agents/nodes.py), and [policies.py](file:///C:/Users/jaswa/Downloads/Dev/FINPILOT-AI/backend/app/agents/policies.py) keeps PostgreSQL transactions short and decoupled from Gemini network latency and HITL approval pauses.

```mermaid
flowchart LR
    START(["START"]) --> RFC["retrieve_financial_context"]
    RFC --> AF["analyze_finances"]
    AF -->|"insufficient_data"| FS["final_summary"]
    AF -->|"sufficient data"| GAP["generate_action_plan"]
    GAP -->|"error_code"| FS
    GAP -->|"draft ready"| VC["validate_calculations"]
    VC -->|"retry_generate (bounded)"| GAP
    VC -->|"error_code"| FS
    VC -->|"math grounded"| ER["evaluate_risk"]
    ER -->|"policy_violation"| FS
    ER -->|"compliant"| PP["persist_plan"]
    PP --> HAI["human_approval_interrupt (LangGraph interrupt)"]
    HAI -->|"approve"| EAA["execute_approved_actions"]
    HAI -->|"revise <= max_revisions"| GAP
    HAI -->|"reject or cancel"| AR["audit_results"]
    EAA --> AR
    AR --> FS
    FS --> STOP(["END"])
```

---

## Authentication and Refresh Token Flow

```mermaid
sequenceDiagram
    actor User
    participant SPA as React Frontend
    participant Proxy as Nginx Proxy
    participant AuthAPI as FastAPI /api/v1/auth
    participant DB as PostgreSQL

    User->>SPA: Sign in / Register
    SPA->>Proxy: POST /api/v1/auth/login (X-Requested-With)
    Proxy->>AuthAPI: Forward request + X-Real-IP
    AuthAPI->>DB: Verify scrypt hash + update rate_limit_buckets
    AuthAPI->>DB: Insert RefreshToken hash & AuditLog
    AuthAPI-->>SPA: 200 OK { accessToken (tv, jti), Set-Cookie: HttpOnly refresh }

    Note over SPA,AuthAPI: Access token expires or approaches expiry
    SPA->>Proxy: POST /api/v1/auth/refresh (single-flight, credentials: include)
    Proxy->>AuthAPI: Origin / Sec-Fetch-Site validated
    AuthAPI->>DB: SELECT ... FOR UPDATE on refresh_tokens
    alt Token already rotated (reuse detected)
        AuthAPI->>DB: Revoke all user refresh tokens + AuditLog
        AuthAPI-->>SPA: 401 invalid_refresh_token (clear cookie & state)
    else Valid refresh token
        AuthAPI->>DB: Mark old revoked, insert child RefreshToken + new JWT
        AuthAPI-->>SPA: 200 OK { rotated accessToken, Set-Cookie }
    end

    User->>SPA: Logout or Change Password
    SPA->>AuthAPI: POST /logout or /change-password
    AuthAPI->>DB: Insert jti into revoked_tokens OR increment user.token_version
    AuthAPI-->>SPA: 200 OK (outstanding access tokens immediately rejected)
```

---

## Machine Learning Pipeline

```mermaid
flowchart LR
    PG[("PostgreSQL Ledger (Single user_id)")] --> PRE["preprocessing.py: Clean tx, normalize merchants, exclude goal transfers"]
    PRE --> FE["feature_engineering.py: Chronological prior-window z-score, rolling 7d/30d, calendar"]
    FE --> ANOM["anomaly_detection.py: IsolationForest (>=50 tx) or rule fallback"]
    PRE --> FORE["expense_forecasting.py: Ridge regression (>=6 mo) or weighted baseline"]
    PRE --> REC["recurring_expenses.py: Interval & amount CV detection"]
    FE --> CLUST["spending_analysis.py: K-Means (>=15 tx) or descriptive segments + budgets"]
    PRE --> HEALTH["financial_health.py: Goal pace projections + 0-100 Wellness Score"]

    ANOM --> MGR["MLModelManager (Thread offload + OrderedDict LRU max 32 users)"]
    FORE --> MGR
    REC --> MGR
    CLUST --> MGR
    HEALTH --> MGR
    MGR -->|"HMAC-SHA256 verified .joblib"| DISK[(".ml_cache/user_<id>")]
```

---

## Docker Deployment Architecture

```mermaid
flowchart TB
    CLIENT["Client Browser (HTTPS via Cloud TLS LB -> :8080)"] -->|"TCP :8080"| FE

    subgraph InternalNet["Docker Private Bridge Network: finpilot_internal"]
        FE["frontend (nginxinc/nginx-unprivileged, uid 101)"] -->|"/api/v1/* proxy"| BE["backend (Uvicorn Python 3.14, uid 10001, :8000 internal)"]
        MIG["migrate (one-shot alembic + PostgresSaver.setup, advisory lock)"] -->|"Wait healthy & exit 0"| BE
        MIG -->|"5432/tcp"| PG[("postgres:16-alpine (internal only)")]
        BE -->|"5432/tcp asyncpg + psycopg_pool"| PG
    end

    PG --- VOL_DB[("Volume: postgres_prod_data")]
    BE --- VOL_ML[("Volume: ml_cache_data (/app/.ml_cache)")]
```

---

## Database Architecture

```mermaid
erDiagram
    users ||--o{ refresh_tokens : owns
    users ||--o{ revoked_tokens : revokes
    users ||--o{ financial_accounts : holds
    users ||--o{ transactions : records
    users ||--o{ savings_goals : defines
    users ||--o{ goal_contributions : contributes
    users ||--o{ action_plans : owns
    users ||--o{ alerts : receives
    users ||--o{ chat_sessions : opens
    users ||--o{ chat_messages : authors
    users ||--o{ audit_logs : logs
    users ||--o{ agent_runs : launches

    financial_accounts ||--o{ transactions : contains
    financial_accounts ||--o{ goal_contributions : funds
    savings_goals ||--o{ goal_contributions : receives
    transactions ||--o| goal_contributions : links
    action_plans ||--o{ action_plan_steps : decomposes
    action_plans ||--o{ alerts : triggers
    action_plans ||--o{ chat_messages : attaches
    action_plans ||--o{ agent_runs : produces
    chat_sessions ||--o{ chat_messages : stores

    users {
        uuid id PK
        varchar email UK
        varchar role
        int token_version
        bool is_active
    }
    financial_accounts {
        uuid id PK
        uuid user_id FK
        varchar name
        varchar account_type
        numeric current_balance
    }
    transactions {
        uuid id PK
        uuid user_id FK
        uuid account_id FK
        varchar category
        numeric amount
        varchar type
        date occurred_on
        bool is_anomaly
    }
    savings_goals {
        uuid id PK
        uuid user_id FK
        numeric target_amount
        numeric current_amount
        date deadline
    }
    agent_runs {
        uuid id PK
        uuid user_id FK
        varchar thread_id UK
        varchar status
        uuid action_plan_id FK
    }
    rate_limit_buckets {
        varchar bucket_key PK
        timestamptz window_started_at
        int request_count
    }
```

In addition to the 15 domain/security/Alembic tables above, LangGraph initializes 4 PostgreSQL checkpoint tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_migrations`, `checkpoint_writes`) during startup migration.

---

## Security Mechanisms

- **Authentication & Token Hygiene**: `scrypt` password hashing (`16384` N, `8` r, `1` p), `HS256` JWTs (`15 min` lifetime), single-use `RefreshToken` rotation with reuse detection under `SELECT ... FOR UPDATE`, immediate access token revocation via `revoked_tokens` (`jti`) on logout, and global session invalidation via `User.token_version` on password change.
- **CSRF & CORS Controls**: `HttpOnly` refresh cookies paired with `Origin`, `Referer`, and `Sec-Fetch-Site` enforcement on `/auth/refresh` and `/auth/logout`, custom `X-Requested-With: XMLHttpRequest` header from the API client, and explicit `CORS_ORIGINS` validation rejecting `*` in production.
- **Trusted Proxy Enforcement**: `backend` binds only on internal `finpilot_internal` (`8000/tcp`), Uvicorn `--forwarded-allow-ips` restricts proxy trust to private RFC1918/Docker CIDRs (`127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16`), Nginx overwrites `X-Forwarded-For` with `$remote_addr`, and `rate_limit_auth` relies on Uvicorn-resolved `request.client.host` rather than client-spoofable headers.
- **Multi-Worker Rate Limiting**: Atomic PostgreSQL UPSERT buckets (`rate_limit_buckets`) shared across worker processes (`auth`, `copilot`, `agent`, `analytics`, `analytics_retrain`).
- **HTTP Hardening & Payload Limits**: ASGI `SecurityHeadersMiddleware` (`nosniff`, `DENY`, `strict-origin-when-cross-origin`, `Permissions-Policy`, `no-store` on `/auth/*`, `HSTS` in production/HTTPS), `PayloadSizeLimitMiddleware` (`1 MiB`), and Nginx `client_max_body_size 2m`.
- **HTTPS Cookie Requirement**: Set `REFRESH_COOKIE_SECURE=true` and `CORS_ORIGINS=https://your-domain.com` behind TLS termination in public deployments. Keep `REFRESH_COOKIE_SECURE=false` strictly for local HTTP testing.

---

## REST API Overview

All endpoints live under `/api/v1` (Swagger `/docs` disabled automatically when `APP_ENV=production`):

| Module | Endpoints |
| :--- | :--- |
| **Health** | `GET /health`, `GET /health/ready` |
| **Auth** | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `PATCH /auth/me`, `POST /auth/change-password` |
| **Accounts** | `GET /accounts`, `GET /accounts/{id}`, `POST /accounts`, `PATCH /accounts/{id}`, `DELETE /accounts/{id}` |
| **Transactions** | `GET /transactions`, `GET /transactions/{id}`, `POST /transactions`, `PATCH /transactions/{id}`, `DELETE /transactions/{id}` |
| **Dashboard** | `GET /dashboard/summary`, `GET /dashboard/cashflow`, `GET /dashboard/categories` |
| **Goals** | `GET /goals`, `GET /goals/{id}`, `POST /goals`, `PATCH /goals/{id}`, `DELETE /goals/{id}`, `GET /goals/{id}/contributions`, `POST /goals/{id}/contributions` |
| **Alerts & Plans** | `GET /alerts`, `GET /alerts/unread-count`, `PATCH /alerts/{id}/read`, `POST /alerts/read-all`, `GET /action-plans`, `POST /action-plans/{plan_id}/steps/{step_id}/execute`, `POST /action-plans/{plan_id}/steps/{step_id}/dismiss` |
| **AI Copilot** | `GET /copilot/sessions`, `POST /copilot/sessions`, `GET /copilot/sessions/{id}`, `PATCH /copilot/sessions/{id}`, `DELETE /copilot/sessions/{id}`, `GET /copilot/sessions/{id}/messages`, `POST /copilot/sessions/{id}/messages` |
| **Action Agent** | `POST /agent/runs`, `GET /agent/runs`, `GET /agent/runs/{id}`, `POST /agent/runs/{id}/approve`, `POST /agent/runs/{id}/reject`, `POST /agent/runs/{id}/revise`, `POST /agent/runs/{id}/cancel` |
| **ML Analytics** | `GET /analytics/overview`, `GET /analytics/anomalies`, `GET /analytics/expense-forecast`, `GET /analytics/recurring-expenses`, `GET /analytics/spending-patterns`, `GET /analytics/budget-recommendations`, `GET /analytics/goal-projections`, `GET /analytics/financial-health`, `POST /analytics/retrain` |

---

## Screenshots

Captured from the running containerized application at `http://localhost:8090` using a disposable showcase account with synthetic INR figures (no personal emails, tokens, or fabricated AI outputs; the application currently implements a unified light theme):

| Authentication | Executive Dashboard |
| :---: | :---: |
| ![Login Screen](docs/screenshots/01_login.png) | ![Financial Dashboard](docs/screenshots/02_dashboard.png) |

| Predictive Analytics & Wellness | Transactions & Anomaly Audit |
| :---: | :---: |
| ![Predictive Analytics](docs/screenshots/03_predictive_analytics.png) | ![Transactions View](docs/screenshots/04_transactions.png) |

| Savings Goals & Vaults | Smart Alerts |
| :---: | :---: |
| ![Savings Goals](docs/screenshots/05_goals.png) | ![Smart Alerts](docs/screenshots/06_alerts.png) |

| AI Copilot Chat | LangGraph Action Agent |
| :---: | :---: |
| ![AI Copilot](docs/screenshots/07_copilot.png) | ![Action Agent](docs/screenshots/08_action_agent.png) |

---

## Project Folder Structure

```text
FINPILOT-AI/
├── .dockerignore
├── .env.example
├── .gitignore
├── README.md
├── docker-compose.yml              # Local development PostgreSQL service
├── docker-compose.prod.yml         # Full containerized production stack
├── docs/
│   └── screenshots/                # Verified UI screenshots (01–08 PNGs)
├── backend/
│   ├── Dockerfile                  # Multi-stage Python 3.14 non-root runtime
│   ├── alembic.ini
│   ├── requirements.txt            # Full dev + test dependencies
│   ├── requirements.prod.txt       # Minimal production runtime dependencies
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/               # Initial schema, agent_runs, phase 11 hardening
│   ├── app/
│   │   ├── main.py
│   │   ├── agents/                 # graph.py, nodes.py, policies.py, prompts.py, state.py, tools.py
│   │   ├── api/v1/                 # FastAPI REST routers
│   │   ├── core/                   # config.py, database.py, exceptions.py, security.py
│   │   ├── db/                     # migrate.py, seed.py
│   │   ├── ml/                     # anomaly_detection, expense_forecasting, feature_engineering, ...
│   │   ├── models/                 # base.py, finance.py, intelligence.py, user.py
│   │   ├── schemas/                # Pydantic v2 CamelCase API schemas
│   │   └── services/               # Business logic & Gemini orchestration
│   └── tests/                      # Automated PostgreSQL & ML integration suites
└── frontend/
    ├── Dockerfile                  # Multi-stage Node 24 -> unprivileged Nginx runtime
    ├── nginx.conf                  # Same-origin /api/v1 proxy, caching, gzip, headers
    ├── package.json
    ├── vite.config.ts
    ├── src/
    │   ├── App.tsx                 # React.lazy code-split workspace shell
    │   ├── api/                    # Centralized single-flight refresh HTTP client & modules
    │   ├── components/             # Modals, Navbar, Sidebar, AuthScreen
    │   ├── context/                # AuthProvider, FinancialProvider, typed hooks
    │   ├── types/                  # Shared TS domain interfaces & INR helpers
    │   └── views/                  # Dashboard, ActionAgent, CopilotChat, Transactions, Goals, Alerts
    └── tests/                      # Node native unit tests for client & services
```

---

## Local Installation (Windows PowerShell)

### 1. Environment & PostgreSQL Setup

```powershell
Copy-Item .env.example .env
# Edit .env: set APP_ENV=development, DEBUG=true, REFRESH_COOKIE_SECURE=false,
# CORS_ORIGINS=http://localhost:5173, strong JWT_SECRET_KEY, POSTGRES_PASSWORD,
# DATABASE_URL=postgresql+asyncpg://finpilot:<password>@localhost:5432/finpilot_db, and GEMINI_API_KEY.

docker compose up -d postgres
```

### 2. Backend Virtual Environment, Migrations & API Startup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

*(Optional local demo seeding during `APP_ENV=development`: `.\.venv\Scripts\python.exe -m app.db.seed`.)*

### 3. Frontend Setup & Vite Startup

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:5173` (Vite proxies `/api` requests automatically or uses `VITE_API_BASE_URL` defaulting to `http://127.0.0.1:8000/api/v1`).

---

## Docker Deployment

### Local Production Stack Verification

1. Configure `.env` with strong secrets (`APP_ENV=production`, `DEBUG=false`, `CORS_ORIGINS=http://localhost:8080`, `REFRESH_COOKIE_SECURE=false` for local HTTP only).
2. Build and launch:

```powershell
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
```

3. Verify readiness through Nginx: `http://localhost:8080/api/v1/health/ready` (`FRONTEND_PORT` is configurable if port `8080` is occupied on the host).

### Cloud Server Preparation Notes

- **Baseline VM**: 2 vCPU, 4 GB RAM, 25 GB SSD (Linux with Docker Engine and Compose v2).
- **HTTPS / Reverse Proxy**: Terminate TLS 1.2/1.3 in front of container port `8080`, set `X-Forwarded-Proto: https`, set `REFRESH_COOKIE_SECURE=true`, and configure `CORS_ORIGINS=https://your-domain.com`.
- **Migration & Rollback**: `migrate` runs `python -m app.db.migrate` under advisory lock `78123401` before `backend` starts. Pin release image tags for deterministic rollback (`docker compose -f docker-compose.prod.yml up -d --no-deps backend frontend`).

---

## Environment Variable Configuration

See [.env.example](file:///C:/Users/jaswa/Downloads/Dev/FINPILOT-AI/.env.example) for the complete annotated template covering `APP_ENV`, `DEBUG`, `LOG_LEVEL`, `DATABASE_URL`, `DB_POOL_*`, `JWT_SECRET_KEY`, `REFRESH_COOKIE_*`, `GEMINI_*` (backend-only), `AGENT_*`, `ML_*`, `CORS_ORIGINS`, `VITE_API_BASE_URL=/api/v1`, and `FRONTEND_PORT`.

---

## Database Backup and Restoration

Never run `docker compose down -v` against production data.

```powershell
# Hot logical backup
docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U finpilot -d finpilot_db > finpilot_backup.sql

# Isolated restoration verification (never overwrite live database before verifying)
docker compose -f docker-compose.prod.yml exec -T postgres psql -U finpilot -d postgres -c "CREATE DATABASE finpilot_restore_test;"
Get-Content finpilot_backup.sql | docker compose -f docker-compose.prod.yml exec -T postgres psql -U finpilot -d finpilot_restore_test
```

---

## Testing and Code Coverage

All commands below were executed against the repository (PostgreSQL `finpilot_test_db` for backend integration tests):

| Check | Command | Measured Result |
| :--- | :--- | :--- |
| **Backend Deterministic Suite** | `.\.venv\Scripts\python.exe -m pytest -k "not live_gemini"` | **`59 passed, 2 deselected`** |
| **Backend Line Coverage** | `.\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing -k "not live_gemini"` | **`92%`** (`4,632` stmts, `387` missed — measured Phase 11) |
| **Frontend Unit Tests** | `node --experimental-strip-types --test tests\apiClient.test.ts tests\apiServices.test.ts` | **`9/9 passed`** |
| **TypeScript & Frontend Build** | `npm.cmd run build` (`tsc -b && vite build`) | **Passed** |
| **Frontend Lint** | `npm.cmd run lint` (`oxlint`) | **`0 warnings, 0 errors`** |
| **Python Dependency Audit** | `.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt` | **No known vulnerabilities** (Phase 11 audit) |
| **NPM Dependency Audit** | `npm.cmd audit --json` | **`0 vulnerabilities`** across `151` packages (Phase 11 audit) |
| **Docker Production Verification** | `docker compose -f docker-compose.prod.yml ...` | Migrations (`9f4a8e2c1b7d`), restart persistence, `pg_dump`/restore, and Chrome UI on `:8090` verified |

---

## Performance Optimization Results

Measured in Phase 11 against local PostgreSQL + Uvicorn (`dist/` measured on production Vite build):

- **Frontend Code Splitting**: Reduced initial JS footprint from monolith **`764.17 kB` (`214.55 kB` gzip)** down to entry bundle **`35.77 kB` (`10.32 kB` gzip)** plus lazy-loaded vendor and per-view chunks (`vendor-react` `207.13 kB`, `vendor-charts` `375.93 kB`, views `5.45–26.62 kB` loaded on demand).
- **Backend Query & Cache Optimization**: Eliminated N+1 queries in `copilot_service.list_sessions` (`27.67 ms` -> `14.37 ms`) and `agent_service.list_agent_runs` (`10.93 ms` -> `10.49 ms`), added composite PostgreSQL indexes (`ix_action_plans_user_status`, `ix_alerts_user_read_created`, `ix_chat_sessions_user_updated`), and bounded `MLModelManager._memory_cache` to an LRU cap of `32` users.

---

## Known Limitations

- **External Gemini API Quota & Timeouts**: Live Copilot and LangGraph generation depend on external Google Gemini service latency and quota (`gemini-3.6-flash` returned transient `503`/`504` errors and `429` rate-limit responses during containerized verification probes).
- **Statistical & ML Minimum Data Thresholds**: Per-user Scikit-learn `IsolationForest` requires `>= 50` ordinary expenses (`ML_MIN_TRAINING_TRANSACTIONS`), `KMeans` requires `>= 15` distinct expenses, and `Ridge` forecasting requires `>= 6` months of history; below those thresholds, deterministic rule-based / descriptive baselines are used transparently.
- **No Automated External Bank API Integration**: External action plan steps (`freeze_subscription`, `auto_transfer`, `negotiate_bill`) intentionally return `manual_action_required` guidance rather than modifying third-party accounts.
- **UI Theme**: The frontend currently renders a unified light theme (`#f8fafc`); a dark/light theme switcher is not implemented.
- **Deployment Scope**: Containerized verification ran locally on Docker Desktop (`http://localhost:8090`); public cloud provisioning and DNS/TLS deployment have not been performed.

---

## Original Repository Attribution and Permissions

- **Original Prototype**: [https://github.com/renviiisjay/actionmate-ai](https://github.com/renviiisjay/actionmate-ai)
- **Original Author**: **Renvi Vemuri**
- **License & Redistribution Status**: **No open-source `LICENSE` file or explicit redistribution permission was found in the original `actionmate-ai` repository.** Original attribution has been preserved and no synthetic license (MIT, Apache, etc.) has been added. **Public GitHub publication or third-party redistribution is blocked until explicit permission or a license is granted by the original author.**

# Agri AI Knowledge Engine

Independent web-based **Agricultural Knowledge Management and Processing System** for collecting, processing, organising, storing, reviewing, and retrieving agricultural knowledge.

> **Current Phase:** Step 1 — Initial Project Skeleton & Architecture Foundation  
> Document upload processing (Docling), Supabase PostgreSQL / pgvector integration, Supabase Storage, and hosted LLM functionality are planned for subsequent steps.

## Project Documentation

- [System Architecture & Analysis](docs/architecture.md)

## Repository Structure

```text
.
├── docs/              # Architecture documentation
├── backend/           # FastAPI Python backend
├── frontend/          # Next.js TypeScript + Tailwind CSS frontend
├── .env.example       # Environment variable reference note
└── README.md
```

## Prerequisites

- **Node.js** 20+ (verified with `v24.16.0`) and **npm**
- **Python** 3.11+ (verified with `3.14.5`)
  - *Note:* When adding Docling in a later step, check wheel support for your Python version (Python 3.12/3.13 may be recommended for ML dependencies).

No external database, Supabase project, or AI API keys are required to run the Step 1 skeleton.

---

## Quick Start

### 1. Start the Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify backend endpoints:
- Health check: http://127.0.0.1:8000/api/v1/health
- Test connection endpoint: http://127.0.0.1:8000/api/v1/system/test-connection
- Interactive API docs (dev): http://127.0.0.1:8000/docs

### 2. Start the Frontend (Next.js)

Open a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Open http://localhost:3000 in your browser.

---

## Environment Variables

| File | Purpose | Secret Allowed? |
| --- | --- | --- |
| `backend/.env` | App settings, CORS origins, and future Supabase / AI provider keys | Yes (never commit) |
| `frontend/.env.local` | `NEXT_PUBLIC_API_BASE_URL` pointing to the FastAPI server | **No** (exposed to browser) |

## Included Modules (Skeleton)

1. Dashboard (`/`) — Includes live backend connectivity check
2. Document Upload (`/upload`)
3. Processing Queue (`/queue`)
4. Knowledge Library (`/library`)
5. Knowledge Review Centre (`/review`)
6. Source Library (`/sources`)
7. AI Knowledge Testing (`/testing`)
8. Settings (`/settings`)

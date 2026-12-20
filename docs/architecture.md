# Agri AI Knowledge Engine — System Architecture

> **Status:** Step 1 (Initial Skeleton & Architecture Foundation)  
> Document processing (Docling), database persistence (Supabase PostgreSQL / pgvector), object storage (Supabase Storage), and LLM integration are **intentionally deferred** to subsequent steps.

---

## 1. Requirements Analysis

### Project Scope
The **Agri AI Knowledge Engine** is an independent, web-based Agricultural Knowledge Management and Processing System. It is **not** the farmer-facing Agri AI application. Its sole responsibility is to:

1. Collect agricultural source documents (books, research papers, technical publications, articles, tables, images, diagrams).
2. Preserve original uploaded files intact in durable object storage.
3. Process and parse documents into structured text, tables, figures, and metadata.
4. Chunk, index, and embed extracted content with vector representations.
5. Track provenance so every extracted knowledge record retains source-document references and page numbers (and bounding regions where available).
6. Support human-in-the-loop review, approval, editing, and curation before knowledge is marked verified.
7. Enable retrieval and AI-assisted testing against the curated knowledge base.

### Functional Modules (UI & Domain Boundaries)
| Module | Route | Purpose |
| --- | --- | --- |
| Dashboard | `/` | High-level operational status, backend connectivity, and (later) real ingestion/review metrics. |
| Document Upload | `/upload` | Upload agricultural documents with source metadata and duplicate checks. |
| Processing Queue | `/queue` | Monitor ingestion jobs, pipeline stages, retries, and error logs. |
| Knowledge Library | `/library` | Browse, search, and filter extracted and approved knowledge records with source citations. |
| Knowledge Review Centre | `/review` | Human review workflow (approve, edit, reject, flag) for extracted chunks, tables, and entities. |
| Source Library | `/sources` | Manage original documents, authors, publishers, editions, versions, and download original files. |
| AI Knowledge Testing | `/testing` | Run test retrieval and RAG queries to inspect citations, chunks, and LLM responses. |
| Settings | `/settings` | System configuration overview (non-secret indicators for AI provider, processing, and storage). |

### Non-Functional & Architectural Requirements
- **Scale readiness:** Designed to eventually handle thousands of multi-page PDFs/documents, structured tables, and figures.
- **Separation of concerns:** Independent Next.js frontend and FastAPI backend communicating over REST JSON APIs.
- **Layered backend:** Clear separation between API routes, business logic (`services`), database access (`repositories`), storage adapters (`storage`), document processing (`pipeline`), and AI providers (`ai`).
- **Configurable AI provider:** Provider-agnostic LLM and embedding interfaces driven by environment variables (no hardcoded vendor).
- **Security:** Environment-based configuration; secret keys remain strictly server-side in the backend and are never exposed in frontend bundles.
- **Auditability & provenance:** Originals are immutable; extracted knowledge records always link back to `source_document_id`, page number(s), and extraction job version.
- **Observability:** Structured logging, explicit error responses, and no silently swallowed failures.
- **Usability:** Clean white-background interface with orange primary accent (`#F97316` / `#EA580C`), responsive navigation, and plain language suitable for non-technical administrators.

---

## 2. Proposed System Architecture

```mermaid
flowchart LR
    Admin["Administrator Browser"]
    FE["Next.js Frontend\n(TypeScript + Tailwind CSS)"]
    BE["FastAPI Backend\n(REST API + Validation + Logging)"]
    DB["Supabase PostgreSQL\n(+ pgvector extension)"]
    Store["Supabase Storage\n(Original Files & Extracted Assets)"]
    Pipe["Document Processing Pipeline\n(Docling Worker)"]
    LLM["Configurable Hosted LLM\n& Embedding API"]

    Admin --> FE
    FE -->|"HTTP / JSON\nNEXT_PUBLIC_API_BASE_URL"| BE
    BE --> DB
    BE --> Store
    BE -->|"Enqueue / Track Jobs"| Pipe
    Pipe -->|"Read Original / Write Assets"| Store
    Pipe -->|"Persist Records & Embeddings"| DB
    BE -->|"Provider Abstraction"| LLM
```

### Key Design Decisions
- **Frontend never talks directly to Supabase Storage/Database with privileged keys or to LLM APIs.** All privileged operations route through FastAPI.
- **Single-responsibility skeleton for Step 1:** No Supabase, Redis, Celery, or Docling services are required to run the initial skeleton.
- **Asynchronous future ingestion:** Long-running document parsing will run outside the request/response cycle via a dedicated worker/queue pattern (database-backed job queue or task broker added in a later step).

---

## 3. Folder Structure

```text
Agri Ai/
├── docs/
│   └── architecture.md          # System architecture & planning documentation
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app factory, CORS, exception handlers, router registration
│   │   ├── api/
│   │   │   ├── router.py        # Aggregates versioned API routers (/api/v1)
│   │   │   └── v1/
│   │   │       ├── health.py    # Liveness/readiness endpoint
│   │   │       └── system.py    # Test connection & non-secret system info endpoints
│   │   ├── core/
│   │   │   ├── config.py        # Pydantic Settings (env-driven, typed)
│   │   │   ├── errors.py        # Unified JSON error schema & exception handlers
│   │   │   └── logging.py       # Structured application logging setup
│   │   ├── models/              # Future database / ORM entities
│   │   ├── schemas/             # Pydantic request/response contracts
│   │   ├── repositories/        # Database access layer (isolated from services)
│   │   ├── services/            # Business logic layer
│   │   ├── pipeline/            # Future Docling ingestion & chunking pipeline
│   │   ├── ai/                  # Future provider-agnostic LLM & embedding adapters
│   │   └── storage/             # Future Supabase Storage adapter
│   ├── requirements.txt         # Minimal Step 1 Python dependencies
│   ├── .env.example             # Backend environment variable template
│   └── .gitignore
├── frontend/
│   ├── src/
│   │   ├── app/                 # Next.js App Router pages (8 modules)
│   │   ├── components/
│   │   │   ├── layout/          # AppShell, Sidebar, Header
│   │   │   ├── system/          # Live backend connectivity status component
│   │   │   └── ui/              # Reusable UI primitives (StatusBadge, ModulePlaceholder)
│   │   ├── config/
│   │   │   └── navigation.ts    # Single source of truth for module navigation
│   │   ├── lib/
│   │   │   └── api-client.ts    # Typed fetch wrapper for FastAPI communication
│   │   └── types/
│   │       └── api.ts           # Shared API response TypeScript interfaces
│   ├── package.json
│   ├── tsconfig.json
│   ├── next.config.ts
│   ├── postcss.config.mjs
│   ├── .env.example             # Frontend environment variable template (non-secret only)
│   └── .gitignore
├── .env.example                 # Root reference overview (no real secrets)
├── .gitignore
└── README.md
```

---

## 4. Backend Modules

| Package | Responsibility | Step 1 Status |
| --- | --- | --- |
| `app.core.config` | Loads typed configuration from `.env` and environment variables; enforces separation of server secrets. | Implemented |
| `app.core.logging` | Configures consistent timestamped logging across app and request lifecycle. | Implemented |
| `app.core.errors` | Defines standard error payload (`error.code`, `error.message`, `request_id`) and global handlers. | Implemented |
| `app.api.v1.health` | `GET /api/v1/health` for uptime checks and load balancers. | Implemented |
| `app.api.v1.system` | `GET /api/v1/system/test-connection` and `GET /api/v1/system/info` (non-secret metadata). | Implemented |
| `app.services.system_service` | Business logic for assembling system status and test-connection responses. | Implemented |
| `app.repositories` | Dedicated database query layer (Supabase PostgreSQL / pgvector). | Placeholder package |
| `app.models` | Domain & persistence models matching future SQL schema. | Placeholder package |
| `app.storage` | Abstraction for immutable original file storage (Supabase Storage). | Placeholder package |
| `app.pipeline` | Docling parsing, table/figure extraction, normalization, chunking, and embedding orchestration. | Placeholder package |
| `app.ai` | Configurable LLM and embedding client interfaces with provider registry. | Placeholder package |

---

## 5. Planned Database Entities (Supabase PostgreSQL + pgvector)

No tables are created in Step 1. Below is the planned schema foundation to guide Step 2+:

1. **`source_documents`** — Original uploaded document metadata (`id`, `title`, `author`, `publisher`, `publication_year`, `document_type`, `language`, `file_name`, `mime_type`, `file_size_bytes`, `sha256_hash`, `storage_bucket`, `storage_path`, `page_count`, `status`, `created_at`, `updated_at`).
2. **`document_tags` / `source_document_tags`** — Controlled agricultural taxonomy tags (crops, pests, soil, irrigation, climate, region, subject area).
3. **`processing_jobs`** — Tracks each processing attempt (`id`, `source_document_id`, `job_status`, `current_stage`, `attempt_count`, `progress_percent`, `error_code`, `error_message`, `pipeline_version`, `started_at`, `completed_at`, `created_at`).
4. **`processing_job_logs`** — Granular per-stage execution logs for debugging failed parses without silent skips.
5. **`document_pages`** — Optional page-level metadata (`id`, `source_document_id`, `page_number`, `ocr_applied`, `has_tables`, `has_images`, `extracted_text_length`).
6. **`knowledge_records`** — Extracted structured knowledge units (`id`, `source_document_id`, `processing_job_id`, `record_type` [`chunk` | `table` | `figure_caption` | `fact`], `title`, `content`, `structured_json`, `page_start`, `page_end`, `section_heading`, `bounding_box_json`, `review_status` [`pending` | `approved` | `rejected` | `needs_edit`], `version`, `created_at`, `updated_at`).
7. **`knowledge_embeddings`** — Vector records linked to `knowledge_records` (`id`, `knowledge_record_id`, `embedding` `vector(N)`, `provider`, `model_name`, `dimensions`, `created_at`) indexed via HNSW/IVFFlat for similarity search.
8. **`document_assets`** — Extracted images, diagrams, and rendered table snapshots preserved in storage with page references (`id`, `source_document_id`, `page_number`, `asset_type`, `storage_path`, `caption`, `metadata_json`).
9. **`knowledge_reviews`** — Audit trail of human review decisions (`id`, `knowledge_record_id`, `reviewer_id`, `decision`, `previous_content`, `updated_content`, `comments`, `reviewed_at`).
10. **`retrieval_test_logs`** — Optional log of AI Knowledge Testing queries, retrieved citations, latency, and active LLM provider/model settings.
11. **`system_settings`** — Non-secret runtime settings (default chunk size, active provider identifier, review workflow toggles).

---

## 6. How Document Processing Will Work (Future Steps)

```mermaid
flowchart TD
    Upload["1. Upload Document\n(Validate type, size, SHA-256)"]
    StoreOrig["2. Persist Original\n(Immutable in Supabase Storage)"]
    Job["3. Create Processing Job\n(Queued status in PostgreSQL)"]
    Parse["4. Parse with Docling\n(Text, headings, tables, figures, page refs)"]
    Assets["5. Save Extracted Assets\n(Images/diagrams to Storage)"]
    Normalize["6. Normalize & Chunk\n(Preserve page_start/page_end & section)"]
    Embed["7. Generate Embeddings\n(Configurable Embedding Provider)"]
    Index["8. Store Records & Vectors\n(status = pending_review)"]
    Review["9. Human Review Centre\n(Approve / Edit / Reject)"]
    Retrieve["10. Retrieval & AI Testing\n(Hybrid search + grounded citations)"]

    Upload --> StoreOrig --> Job --> Parse --> Assets --> Normalize --> Embed --> Index --> Review --> Retrieve
```

### Provenance Guarantees
- Original files are stored once and never overwritten by pipeline runs.
- Duplicate files can be detected using `sha256_hash`.
- Re-processing a document creates a new `processing_job` linked to a `pipeline_version`.
- Every `knowledge_record` carries `source_document_id`, `processing_job_id`, `page_start`, `page_end`, and optional `section_heading` / `bounding_box_json`.
- Failed stages write explicit errors to `processing_jobs` and `processing_job_logs` so administrators can inspect and retry.

---

## 7. Frontend–Backend Communication

- The Next.js frontend uses a centralized typed API client at `frontend/src/lib/api-client.ts`.
- Base URL is read from `NEXT_PUBLIC_API_BASE_URL` (defaulting to `http://localhost:8000` in local development).
- API routes are versioned under `/api/v1/...`.
- FastAPI configures CORS explicitly using `CORS_ORIGINS` from `backend/.env` (never wildcard `*` in production).
- Standard response envelopes and error formats ensure consistent UI error handling.
- In Step 1, the frontend verifies live communication via:
  - `GET /api/v1/health`
  - `GET /api/v1/system/test-connection`
- All future mutations (document upload, job retries, review approvals, LLM queries) flow through this API boundary so credentials never touch the browser.

---

## 8. External Services & Dependencies

### Required in Step 1
- **Node.js** (tested on v24.16.0) & **npm**
- **Python** (tested on 3.14.5)
- **FastAPI**, **Uvicorn**, **Pydantic Settings** (backend)
- **Next.js**, **React**, **TypeScript**, **Tailwind CSS**, **lucide-react** (frontend)

### Planned for Future Steps (Not Required Now)
| Service / Package | Role |
| --- | --- |
| **Supabase PostgreSQL + pgvector** | Primary relational database and vector similarity index. |
| **Supabase Storage** | Durable object storage for original uploaded documents and extracted figures. |
| **Docling** | Layout-aware document parsing for PDFs, tables, images, and diagrams. |
| **Hosted LLM API** | Configurable answer generation & summarization (e.g., OpenAI, Anthropic, Gemini, or compatible endpoint). |
| **Embedding API / Model** | Vector embeddings for semantic retrieval (kept configurable alongside LLM provider). |
| **Background Worker** | Async job execution for long-running document ingestion pipelines. |

> **Python Runtime Note:** Local development currently runs Python `3.14.5`. When **Docling** and its ML/PDF dependencies (e.g., PyTorch, OCR backends) are introduced in a later step, verify upstream wheel compatibility — pinning a dedicated Python `3.12` or `3.13` virtual environment for the backend worker may be necessary if any Docling dependency does not yet ship Python `3.14` wheels.

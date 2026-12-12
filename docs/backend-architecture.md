# Backend architecture

**Status:** modular boundaries and the application ORM query policy are
implemented. Changes must preserve the behavior described in the
[product specification](../specs/product.md), the existing HTTP API, and stored
data.

## Principles

The backend is a modular monolith: one deployable application contains modules
organized by capability, each with a defined responsibility and owned data.
Modules communicate through their public services, not through each other's
internal code or database tables.

Third-party packages and explicitly shared technical infrastructure may be
used by multiple modules. Business logic, persistence models, repositories, and
internal DTOs belong to their owning module and are not shared.

## Structure

```text
backend/
├── migrations/                  # Alembic migrations
├── pyproject.toml               # Shared dependency management with uv
├── src/custom_rag/              # Installable Python package
│   ├── main.py                  # Application composition and startup
│   ├── settings.py              # Application and Celery configuration
│   ├── shared/                  # Shared technical infrastructure
│   │   ├── database.py
│   │   ├── ollama.py
│   │   ├── dependencies.py
│   │   └── http.py
│   ├── library/                 # Catalog, indexed chunks, and vector retrieval
│   │   ├── router.py
│   │   ├── service.py           # Public service entry point and contracts
│   │   ├── models.py
│   │   ├── schema.py            # HTTP request and response models
│   │   ├── dto.py               # Internal and service-transfer data
│   │   ├── queries.py           # Complex ORM/pgvector queries
│   │   └── repository/
│   │       ├── book_repository.py
│   │       ├── book_chunk_repository.py
│   │       └── chapter_repository.py
│   ├── ingestion/               # PDF uploads, processing, and scan jobs
│   │   ├── router.py
│   │   ├── tasks.py             # Celery task adapter
│   │   ├── dispatcher.py        # Recoverable task publication
│   │   ├── service/
│   │   │   ├── __init__.py      # Public service entry point
│   │   │   ├── book_ingestion_service.py
│   │   │   ├── ingestion_job_service.py
│   │   │   ├── upload_service.py
│   │   │   ├── pdf.py
│   │   │   └── chunking.py
│   │   ├── models.py
│   │   ├── schema.py            # HTTP request and response models
│   │   ├── dto.py               # Internal and service-transfer data
│   │   └── repository/
│   │       └── ingestion_job_repository.py
│   └── search/                  # Search orchestration and answer generation
│       ├── router.py
│       ├── service.py
│       └── schema.py            # HTTP request and response models
└── tests/
```

`src/` separates installable code from project files; `custom_rag` gives the
application its own Python import namespace. The tree illustrates conventions,
not mandatory files: add a repository or `queries.py` only when needed. Each
module's `schema.py` contains its Pydantic HTTP request and response models.
Data-transfer objects such as immutable dataclasses belong in their owning
module's `dto.py`, distinct from database models and HTTP schemas. A dataclass
that is not a transfer object need not be placed there. Cross-module service
contracts remain accessible through the service, not by importing `dto.py`.
Shared HTTP alias configuration belongs in `shared/`, not feature-specific
models.

Use classes for stateful services, repositories, models, and DTOs. Stateless
operations may be module-level functions, including simple services, queries,
processing helpers, and framework callbacks. HTTP route handlers and Alembic
migration entrypoints are also module-level functions.
Keep business logic and orchestration in a module's service layer. When a module
has multiple services or helper files, group them in a `service/` package. Its
`__init__.py` exposes the module's public services and contracts; other modules
must not import implementation files directly. Ingestion separates book processing, job orchestration, and PDF uploads into
separate services, while `library` owns catalog and index operations. The API
validates and saves uploads; the Celery worker handles subsequent indexing, not
the browser-to-server transfer.

## Module responsibilities and data ownership

| Module | Responsibility | Owned data |
|---|---|---|
| `library` | Manage the book catalog, replace book indexes atomically, and retrieve passages. | Books, chapters, chunks, and embeddings. |
| `ingestion` | Accept and process PDFs, track scan jobs, and write indexed content through `library.service`. | Uploaded PDFs and ingestion jobs. |
| `search` | Embed a question, request relevant passages from `library.service`, and generate a grounded answer. | No database tables currently. |

`library` owns replacing a book's chapters and chunks (including their
embeddings) in one database transaction, as well as the catalog endpoint
(`GET /api/books`). Both `ingestion` and `search` call `library.service`;
neither queries `library` tables directly, and `search` does not depend on
`ingestion`.

Cross-module calls use the owning module's service directly in-process. Services
expose the operations and data contracts other modules need, not persistence
models or repositories. The application injects `LibraryService` into both
`BookIngestionService` and `SearchService`; a separate `Protocol` is not
required.

The PostgreSQL database and connection resources are shared infrastructure,
but sharing a database does not grant modules access to each other's tables.
New tables must have a defined owner. Cross-module data needs must be served
through the owner's service rather than a second module's repository or
direct SQL access.

## Dependency rules

Allowed cross-module dependencies:

```text
ingestion ──→ library.service
search    ──→ library.service
```

- A module may import another module only through its `service.py` or
  `service/` package entry point. Public contracts used across modules must be
  exposed there; HTTP schemas and service implementation files are not
  automatically public module contracts.
- Modules may depend on `shared/`, application configuration, and third-party
  libraries. `shared/` must not depend on feature modules.
- `shared/` contains technical capabilities such as database connections and
  the Ollama client. It must not become a home for module-specific business
  rules, persistence models, repositories, or internal DTOs.
- `main.py` composes the application and its dependencies; it does not contain
  business use cases.
- Within a module, routers handle HTTP validation and translation and call
  services; services coordinate use cases and call repositories; repositories
  encapsulate persistence. Routers must not directly import or call
  repositories. Services may use the module's repositories and other modules'
  public services.
- Background task and dispatcher adapters call the owning module's service;
  they do not contain PDF processing or repository logic.
- Dependencies between modules must remain acyclic. Add any new cross-module
  dependency to this document before using it.

## Persistence queries

Application persistence queries must use mapped ORM models and SQLAlchemy
expression APIs rather than handwritten SQL strings. Keep simple queries in
repositories; put complex ORM queries in the owning module's `queries.py`.
Use one class-based repository file per accessed table under `repository/`.
Use consistent verbs for equivalent operations: `find_*` returns an optional
result, `require_*` raises when the result is absent, and `list_*` returns a
collection. Include qualifiers such as `by_id` and `for_update` when relevant.
Keep distinct names for operations with different inputs or behavior.
Repositories encapsulate table operations; service-level operations involving
multiple tables own their shared session and transaction. In particular,
index replacement commits or rolls back chapters, chunks, vectors, and book
status together, without intermediate commits. Alembic migrations manage
schema changes separately.

An ingestion job is also the durable publication record. The dispatcher locks
an undispatched job, publishes its Celery task, then records dispatch. A crash
between publication and that update can publish the same task again, so workers
ignore terminal jobs and use a PostgreSQL advisory lock to prevent concurrent
ingestion. Retrying an interrupted job resets its progress and scans the library
again; previously indexed books are counted as skipped. The synchronous scan
uses the same lock and returns HTTP 409 if another scan is running.

Celery uses late acknowledgements and PGMQ visibility timeouts. Neither the
queue nor the advisory lock provides exactly-once execution. The lock depends
on its database connection remaining alive; it is not a fencing mechanism if
that connection is lost while the worker is still processing. Use one worker
with concurrency one and do not treat these safeguards as a distributed lease.

Vector similarity queries use the mapped `BookChunk` model and pgvector's
SQLAlchemy expressions. The database health check uses a SQLAlchemy expression
without a model because it does not query application data.

## Verification

Import Linter contracts in `backend/pyproject.toml` protect module internals,
restrict shared infrastructure dependencies and direct router-to-repository
imports, and detect cycles. Run
`cd backend && uv run lint-imports`; the test suite also checks representative
forbidden imports. Update the contracts when introducing a feature module or
changing an approved dependency.

Import checks analyze static imports, not arbitrary dynamic imports or direct
SQL. They cannot prove data ownership, transaction boundaries, or runtime
behavior; those also require focused tests and review. The optional PostgreSQL
tests exercise index replacement, rollback, source metadata, dispatch and worker
recovery against isolated PostgreSQL resources; see the
[backend guide](../backend/README.md).

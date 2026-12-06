# Architecture

## 1. Introduction and Objectives

Custom RAG is a local-first application for finding software concepts in technical PDF books. It combines semantic retrieval with a language model so users can get a concise explanation and inspect the supporting book, chapter, and page references.

The current objectives are to:

- Ingest PDFs from `data/`, extracting text page by page and using PDF bookmarks as chapter boundaries when available.
- Split extracted text into overlapping chunks while retaining source metadata.
- Retrieve relevant passages by meaning rather than requiring exact keyword matches.
- Generate an answer grounded in retrieved passages and return the source passages separately for verification.
- Run the frontend, backend, database, and model server locally with Docker Compose. No external model API is required.

Scanned PDFs without an embedded text layer require OCR, which is not currently implemented. Chapter boundaries fall back to an unclassified range when bookmarks are unavailable.

## 2. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor Reader
    participant UI as React UI
    participant API as FastAPI API
    participant Dispatcher as Ingestion dispatcher
    participant Queue as PGMQ in PostgreSQL
    participant Worker as Celery ingestion worker
    participant PDF as PyMuPDF
    participant Embed as Ollama - EmbeddingGemma
    participant LLM as Ollama - Phi-4-mini
    participant DB as PostgreSQL + pgvector

    Note over Reader,DB: PDF ingestion
    Reader->>UI: Drop or select PDF files, or select a folder
    loop For each PDF
        UI->>API: POST /api/ingestion/uploads
        API->>PDF: Validate and copy new PDF to data/uploads/
        API-->>UI: Saved or duplicate
    end
    UI->>API: POST /api/ingestion/uploads/scan
    Note over UI,API: If a scan is active, wait for it and retry
    API->>DB: Save job (QUEUED, awaiting dispatch)
    API-->>UI: 202 Accepted + jobId
    Dispatcher->>DB: Find an undispatched job
    Dispatcher->>Queue: Publish Celery task
    Dispatcher->>DB: Record successful dispatch
    Worker->>Queue: Receive task
    par Background worker
        Worker->>Worker: Discover PDFs under data/
        Worker->>DB: Set job RUNNING and total file count
        loop For each PDF, sequentially
            Worker->>DB: Update current filename
            Worker->>PDF: Extract text by page and read bookmarks
            PDF-->>Worker: Page text and chapter boundaries
            Worker->>Worker: Split into chunks with page references
            Worker->>DB: Save book and set PROCESSING
            Worker->>Embed: Generate chunk embeddings
            Embed-->>Worker: Chunk vectors
            Worker->>DB: Replace chapters, chunks, and vectors in one transaction
            Worker->>DB: Update per-file result and counters
        end
        Worker->>DB: Mark job completed (or completed with errors)
    and UI progress polling
        loop While job is active (every few seconds)
            UI->>API: GET /api/ingestion/jobs/{jobId}
            API->>DB: Read job status and progress
            DB-->>API: Job state
            API-->>UI: Progress and current filename
        end
    end
    UI->>API: GET /api/books
    API->>DB: Read catalog
    DB-->>API: Books and indexing statuses
    API-->>UI: Refresh Library list

    Note over Reader,DB: Semantic search and answer
    Reader->>UI: Ask a question
    UI->>API: POST /api/search
    API->>Embed: Generate query embedding
    Embed-->>API: Query vector
    API->>DB: Find nearest vectors (top 5)
    DB-->>API: Relevant passages and metadata
    API->>LLM: Question plus retrieved passages
    LLM-->>API: Grounded answer with passage references
    API-->>UI: Answer and source passages
    UI-->>Reader: Display answer, book, chapter, and pages
```

The language model does not query PostgreSQL itself. The Python backend performs vector retrieval first and passes the resulting passages to Phi-4-mini as context. The backend also returns the retrieved sources independently of the generated answer so the UI can display them for verification.

## 3. Backend Organization

The FastAPI application is organized as a modular monolith with `ingestion`
and `search` feature packages. `ingestion` owns catalog and vector persistence;
`search` calls its service directly to retrieve passages. This organization
does not change the HTTP routes consumed by the frontend, including
`POST /api/search` and the asynchronous ingestion job endpoints.

The [backend architecture](backend-architecture.md) describes module boundaries,
data ownership, and architectural checks.

Ingestion runs in a separate Celery worker. PostgreSQL stores both job progress
and PGMQ messages; a dispatcher retries publication of queued jobs. The API can
restart without stopping the worker. If the worker dies while processing a job,
an unacknowledged message becomes available again after its visibility timeout.
See the [backend guide](../backend/README.md) for recovery limitations and setup.

## 4. Storage Layer

### Vector database

PostgreSQL with the `pgvector` extension serves two roles: relational catalog storage and vector similarity search. The Python backend writes and queries the `vector_store` table, including the chunk text, embedding vector, and JSON metadata. The configured embedding dimension is 768 and similarity uses cosine distance.

Each vector document carries metadata including `bookId`, `bookTitle`, `chapter`, `pageStart`, and `pageEnd`. During search, the question is embedded with the same EmbeddingGemma model used during ingestion; pgvector returns up to five similar passages subject to a similarity threshold.

### LLM providers

Ollama runs as a Docker Compose service, with model files persisted in the `ollama-data` volume. The Python backend connects to it over HTTP at `http://ollama:11434`.

- **EmbeddingGemma** converts PDF chunks and search questions into 768-dimensional vectors. It is used for retrieval, not answer generation.
- **Phi-4-mini** receives the question and retrieved passages, then writes a grounded response. It has no direct database access and is instructed to use only the supplied passages.

### Traditional storage

PDFs uploaded through the UI are copied to `data/uploads/` on the server host.
The API handles the upload and validation; indexing runs separately in the
Celery worker. The backend enforces a 500 MiB per-file limit and skips content
already present under `data/` by SHA-256 checksum. Distinct content with the same
filename is stored separately. Original folder hierarchy and subsequent changes
are not synchronized. Users can also place PDFs directly under `data/` and
start a manual scan. The backend mounts `data/` read-write for uploads; the
worker mounts it read-only. PDFs are not copied into PostgreSQL and are
excluded from Git. The application has no authentication and should only be
exposed to trusted users and networks.

Alembic migrations create missing relational tables for the catalog and source text. The initial migration also creates missing indexes and the vector extension, and records the Alembic revision. It leaves existing tables and rows in place but does not validate that an existing schema or vector dimension is compatible. Back up an existing database before migration:

- `books`: title, optional author, source filename, SHA-256 checksum, indexing status, and creation time. The current ingestion flow derives the title from the filename; it does not yet extract the author.
- `chapters`: chapter number and title, page range, and a foreign key to the book.
- `book_chunks`: chunk text, ordinal, source page range, and foreign keys to the book and chapter.
- `ingestion_jobs`: UUID, job status, file counters, current filename, latest error, and lifecycle timestamps. The UI polls this record to show scan progress and resumes polling it after a page reload.

The chunker uses a configurable maximum of 4,000 characters with 400 characters of overlap by default. PostgreSQL data and Ollama models persist in the `postgres-data` and `ollama-data` Docker volumes respectively.

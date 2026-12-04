# Python backend migration acceptance

These are compatibility expectations for replacing the Java backend with FastAPI and uv. They supplement the [product specification](product.md); they are not evidence that every check has passed.

## API and behavior

- Keep the React frontend and existing HTTP routes: `GET /api/books`, `POST /api/search`, `POST /api/ingestion/scan`, `POST /api/ingestion/jobs`, and `GET /api/ingestion/jobs/{jobId}`.
- Preserve successful JSON response shapes, including camel-case book, job, and source metadata, and the `202` response for starting an ingestion job.
- Preserve PDF discovery, page and chapter references, overlapping chunks, checksum-based skipping, per-file failures, and persisted scan progress.
- Retrieve up to five passages using cosine similarity and the existing embedding model; return sources separately and do not generate an answer when no relevant passages are found.

## Data compatibility

- Preserve existing PostgreSQL catalog, chunk, job, and `vector_store` rows and their source metadata. The baseline must work with both a fresh database and the previous Flyway-managed schema without dropping existing data.
- Back up an existing database and verify its schema and vector dimensions before applying the baseline. The baseline creates missing objects but does not validate an existing schema.

## Verification

- Run backend tests and Ruff checks as described in the [backend guide](../backend/README.md), plus the frontend build and lint checks.
- Test migration against a copy of an existing database, confirming catalog and vector rows remain readable, and test fresh database initialization.
- Exercise PDF ingestion, job status, duplicate scanning, search, source metadata, and the no-results response. Run the [RAG evaluation](rag-evaluation.md) with configured cases, indexed books, and the actual Ollama models before declaring end-to-end parity.

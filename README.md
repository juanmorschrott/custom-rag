# Custom RAG

Find where software concepts are explained in your technical books, with book, chapter, and page references.

#### Injest Books

![Custom RAG ingestion](docs/images/injest.png)

#### Search

![Custom RAG search result](docs/images/search.png)

## Architecture Documentation

[Architecture overview](docs/architecture.md)

## Development with AI

- [Agent instructions](AGENTS.md)
- [Current product specification](specs/product.md)
- [Python migration acceptance criteria](specs/python-migration.md)
- [RAG evaluation guide and cases](specs/rag-evaluation.md)

## Quick Start

Requires Docker Compose, GNU Make, `curl`, `jq`, and an internet connection for the initial image/model downloads.

Start the services:

```bash
docker compose up --build -d
```

Download the models into the persistent Ollama volume:

```bash
docker compose exec ollama ollama pull embeddinggemma:latest
docker compose exec ollama ollama pull qwen2.5:3b
```

Copy PDF files to `data/` (subfolders, including the previous `data/books/`, are supported), open [http://localhost:3000](http://localhost:3000), select **Library**, and click **Scan library**. Only files with a `.pdf` extension are considered. Progress and per-book status appear in the UI. You can then search from **Search**.

The PDFs stay local and are excluded from Git. Scanned/image-only PDFs need OCR. CPU inference works but may be slow.

CLI shortcuts are also available: `make up`, `make models`, `make index-books`, `make search QUERY="your question"`, and `make down`.

Run backend tests with `cd backend && uv sync && uv run pytest`, frontend checks with `cd frontend && npm run build && npm run lint`, and the RAG harness with `make rag-eval` after adding evaluation cases and indexing books. Run the harness's own tests with `make test-rag-eval`.

For local Python development, linting, formatting checks, and existing database migration notes, see the [backend guide](backend/README.md).

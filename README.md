# Custom RAG

Find where software concepts are explained in your technical books, with book, chapter, and page references.

#### Library

![Library with PDF upload and indexing status](docs/images/library-v2.png)

#### Search

![Custom RAG search result](docs/images/search-v2.png)

Screenshots use illustrative books and search results.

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
docker compose exec ollama ollama pull phi4-mini:latest
```

Open [http://localhost:3000](http://localhost:3000), select **Library**, and drag PDF files into the upload area or use **Choose PDF files**. To upload a folder, use **Add folder**; PDFs in subfolders are included and other files are ignored. Each PDF must be valid, not require a password to open, and be no larger than 500 MiB. The UI shows upload progress and starts a scan when the uploads finish. Once indexing completes, search from **Search**.

The service keeps its own copies under `data/uploads/`, skips files with identical content, and does not overwrite different PDFs with the same name. The original folder structure is not preserved, and later changes to your original files are not synchronized. Folder selection depends on browser support; use **Choose PDF files** if it is unavailable. Keep the page open until the upload finishes and the scan starts; if interrupted, use **Scan library** to index any copies already uploaded.

Alternatively, copy PDFs directly into `data/` and click **Scan library**. Subfolders, including the previous `data/books/`, are supported; only `.pdf` files are scanned. The library lives on the server host and is excluded from Git. Scanned/image-only PDFs need OCR. CPU inference works but may be slow. The application has no authentication; expose it only to trusted users and networks.

CLI shortcuts are also available: `make up`, `make models`, `make index-books`, `make search QUERY="your question"`, and `make down`.

Run backend tests with `cd backend && uv sync && uv run pytest`, frontend checks with `cd frontend && npm run build && npm run lint`, and the RAG harness with `make rag-eval` after adding evaluation cases and indexing books. Run the harness's own tests with `make test-rag-eval`.

For local Python development, linting, formatting checks, and existing database migration notes, see the [backend guide](backend/README.md).

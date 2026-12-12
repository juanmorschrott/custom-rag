import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from custom_rag.ingestion.router import router as ingestion_router
from custom_rag.ingestion.service import BookIngestionService, IngestionJobService
from custom_rag.library.router import router as library_router
from custom_rag.library.service import LibraryService
from custom_rag.search.router import router as search_router
from custom_rag.settings import get_settings
from custom_rag.shared.database import engine
from custom_rag.shared.ollama import OllamaClient, OllamaError

settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    with httpx.Client(timeout=settings.ollama_timeout_seconds) as client:
        app.state.ollama = OllamaClient(settings, client)
        app.state.library_service = LibraryService(engine)
        app.state.ingestion_service = BookIngestionService(
            settings, app.state.ollama, app.state.library_service
        )
        app.state.ingestion_job_service = IngestionJobService(engine)
        yield


async def ollama_error_handler(request: Request, error: Exception) -> JSONResponse:
    logger.error("Ollama service request failed: %s", error)
    return JSONResponse(status_code=503, content={"detail": "Ollama service unavailable"})


app = FastAPI(
    title="Custom RAG API",
    lifespan=lifespan,
    telemetry={"tracing": False, "metrics": False, "logs": False},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(library_router)
app.include_router(ingestion_router)
app.include_router(search_router)


app.add_exception_handler(OllamaError, ollama_error_handler)


@app.get("/health")
def health() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(select(1))
    return {"status": "UP"}

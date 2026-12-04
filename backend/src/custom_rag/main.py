import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from custom_rag.api.catalog import router as catalog_router
from custom_rag.api.ingestion import router as ingestion_router
from custom_rag.api.search import router as search_router
from custom_rag.config import get_settings
from custom_rag.database import engine
from custom_rag.ollama import OllamaClient, OllamaError

settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    with httpx.Client(timeout=settings.ollama_timeout_seconds) as client:
        app.state.ollama = OllamaClient(settings, client)
        yield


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
app.include_router(catalog_router)
app.include_router(ingestion_router)
app.include_router(search_router)


@app.exception_handler(OllamaError)
async def ollama_error_handler(request: Request, error: OllamaError) -> JSONResponse:
    logger.error("Ollama service request failed: %s", error)
    return JSONResponse(status_code=503, content={"detail": "Ollama service unavailable"})


@app.get("/health")
@app.get("/actuator/health")
def health() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "UP"}

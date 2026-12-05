import logging
from typing import Any

import httpx

from custom_rag.settings import Settings

logger = logging.getLogger(__name__)


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client or httpx.Client(timeout=settings.ollama_timeout_seconds)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        response = self._post(
            "/api/embed",
            {"model": self.settings.ollama_embedding_model, "input": texts},
        )
        embeddings = response.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise OllamaError("Ollama returned an unexpected embedding response")
        if any(not isinstance(vector, list) for vector in embeddings):
            raise OllamaError("Ollama returned an invalid embedding vector")
        if any(len(vector) != self.settings.embedding_dimensions for vector in embeddings):
            raise OllamaError("Ollama embedding dimensions do not match EMBEDDING_DIMENSIONS")
        return embeddings

    def answer(self, system_prompt: str, user_prompt: str) -> str:
        response = self._post(
            "/api/chat",
            {
                "model": self.settings.ollama_chat_model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
        )
        message = response.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise OllamaError("Ollama returned an empty chat response")
        return content

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.post(
                f"{self.settings.ollama_base_url.rstrip('/')}{path}",
                json=payload,
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as error:
            logger.exception("Ollama request failed: %s", path)
            raise OllamaError(f"Ollama request failed: {path}") from error
        if not isinstance(body, dict):
            raise OllamaError(f"Ollama returned an invalid response: {path}")
        return body

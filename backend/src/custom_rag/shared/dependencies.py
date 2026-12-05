from typing import Annotated

from fastapi import Depends, Request

from custom_rag.shared.ollama import OllamaClient


class OllamaProvider:
    def __call__(self, request: Request) -> OllamaClient:
        return request.app.state.ollama


get_ollama = OllamaProvider()
OllamaDep = Annotated[OllamaClient, Depends(get_ollama)]

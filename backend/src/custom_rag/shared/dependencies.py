from typing import Annotated

from fastapi import Depends, Request
from sqlmodel import Session

from custom_rag.shared.database import get_session
from custom_rag.shared.ollama import OllamaClient


def get_ollama(request: Request) -> OllamaClient:
    return request.app.state.ollama


OllamaDep = Annotated[OllamaClient, Depends(get_ollama)]
SessionDep = Annotated[Session, Depends(get_session)]

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(
        default="postgresql+psycopg://custom_rag:custom_rag@localhost:5433/custom_rag",
        validation_alias=AliasChoices("DATABASE_URL", "SPRING_DATASOURCE_URL"),
    )
    books_directory: Path = Field(default=Path("../data/books"), validation_alias="BOOKS_DIRECTORY")
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "phi4:latest"
    ollama_embedding_model: str = "embeddinggemma:latest"
    embedding_dimensions: int = Field(default=768, gt=0)
    chunk_size: int = Field(default=4000, gt=0, validation_alias="INGESTION_CHUNK_SIZE")
    chunk_overlap: int = Field(default=400, ge=0, validation_alias="INGESTION_CHUNK_OVERLAP")
    ollama_timeout_seconds: float = Field(default=180.0, gt=0)

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if value.startswith("jdbc:postgresql://"):
            return value.removeprefix("jdbc:").replace("postgresql://", "postgresql+psycopg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("Chunk overlap must be smaller than chunk size")
        return self

    @staticmethod
    @lru_cache
    def get() -> "Settings":
        return Settings()


get_settings = Settings.get

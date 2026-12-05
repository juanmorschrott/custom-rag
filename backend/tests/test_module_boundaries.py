import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("source", "import_statement", "expected_contract"),
    [
        ("search/service.py", "import custom_rag.ingestion.models", "Ingestion internals"),
        (
            "search/service.py",
            "import custom_rag.ingestion.repository.book_repository",
            "Ingestion internals",
        ),
        ("search/service.py", "import custom_rag.ingestion.service.pdf", "Ingestion internals"),
        (
            "search/service.py",
            "from custom_rag.ingestion.service.index_service import IndexService",
            "Ingestion internals",
        ),
        ("search/service.py", "import custom_rag.ingestion.schema", "Ingestion internals"),
        ("search/service.py", "import custom_rag.ingestion", "Ingestion internals"),
        (
            "ingestion/router.py",
            "import custom_rag.ingestion.repository.ingestion_job_repository",
            "Routers do not import repositories",
        ),
        (
            "ingestion/catalog_router.py",
            "import custom_rag.ingestion.repository.book_repository",
            "Routers do not import repositories",
        ),
        ("shared/http.py", "import custom_rag.ingestion.service", "Shared infrastructure"),
        (
            "ingestion/service/ingestion_job_service.py",
            "import custom_rag.search.service",
            "Application modules",
        ),
    ],
)
def test_architecture_rejects_forbidden_imports(
    tmp_path: Path, source: str, import_statement: str, expected_contract: str
) -> None:
    backend = Path(__file__).resolve().parents[1]
    package = tmp_path / "custom_rag"
    shutil.copytree(
        backend / "src/custom_rag", package, ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copy(backend / "pyproject.toml", tmp_path / "pyproject.toml")
    target = package / source
    with target.open("a") as source_file:
        source_file.write(f"\n{import_statement}\n")

    result = subprocess.run(
        [str(Path(sys.executable).parent / "lint-imports"), "--no-cache"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert any(
        expected_contract in line and "BROKEN" in line for line in result.stdout.splitlines()
    ), result.stdout

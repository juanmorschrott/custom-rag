import ast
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
            "from custom_rag.ingestion.service.service import IndexService",
            "Ingestion internals",
        ),
        ("search/service.py", "import custom_rag.ingestion.schema", "Ingestion internals"),
        ("search/service.py", "import custom_rag.ingestion", "Ingestion internals"),
        ("shared/http.py", "import custom_rag.ingestion.service", "Shared infrastructure"),
        (
            "ingestion/service/service.py",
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


def test_module_level_functions_are_limited_to_http_routes() -> None:
    package = Path(__file__).resolve().parents[1] / "src/custom_rag"
    for path in package.rglob("*.py"):
        tree = ast.parse(path.read_text())
        functions = [
            node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        if path.name.endswith("router.py"):
            continue
        if path.name == "main.py":
            functions = [node for node in functions if node.name != "health"]
        assert not functions, (
            f"{path}: unexpected module-level functions: {[f.name for f in functions]}"
        )

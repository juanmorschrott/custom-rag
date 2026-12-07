import hashlib
import logging
import os
import tempfile
from pathlib import Path
from typing import BinaryIO

import pymupdf

logger = logging.getLogger(__name__)
MAX_PDF_BYTES = 500 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024


class InvalidUploadError(ValueError):
    pass


class UploadTooLargeError(ValueError):
    pass


class UploadBusyError(RuntimeError):
    pass


def save_pdf(directory: Path, filename: str, source: BinaryIO) -> bool:
    _validate_filename(filename)

    directory.mkdir(parents=True, exist_ok=True)
    staging = directory / ".upload-staging"
    staging.mkdir(exist_ok=True)
    temporary_path, checksum, size = _stream_to_tempfile(staging, source)

    try:
        _validate_pdf(temporary_path)
        if _duplicate_exists(directory, checksum, size):
            return False
        _publish_upload(temporary_path, directory / "uploads" / checksum, filename)
        logger.info("Saved uploaded PDF '%s'", filename)
        return True
    finally:
        temporary_path.unlink(missing_ok=True)


def _validate_filename(filename: str) -> None:
    if (
        not filename
        or filename in {".", ".."}
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
        or Path(filename).suffix.lower() != ".pdf"
    ):
        raise InvalidUploadError("A PDF filename without a path is required")


def _stream_to_tempfile(staging: Path, source: BinaryIO) -> tuple[Path, str, int]:
    digest = hashlib.sha256()
    size = 0
    with tempfile.NamedTemporaryFile(dir=staging, suffix=".tmp", delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            while chunk := source.read(CHUNK_BYTES):
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    raise UploadTooLargeError("PDF exceeds the 500 MiB limit")
                digest.update(chunk)
                temporary.write(chunk)
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            raise
    return temporary_path, digest.hexdigest(), size


def _validate_pdf(path: Path) -> None:
    try:
        with pymupdf.open(path, filetype="pdf") as document:
            if not document.is_pdf or document.needs_pass:
                raise InvalidUploadError("PDF must be valid and not password-protected")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError) as error:
        raise InvalidUploadError("File is not a valid PDF") from error


def _duplicate_exists(directory: Path, checksum: str, size: int) -> bool:
    for existing in directory.rglob("*"):
        if (
            existing.is_file()
            and existing.suffix.lower() == ".pdf"
            and existing.stat().st_size == size
        ):
            with existing.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() == checksum:
                    return True
    return False


def _publish_upload(temporary_path: Path, destination: Path, filename: str) -> None:
    # Claiming the checksum directory with mkdir + os.link publishes the file atomically
    # and rejects concurrent uploads of identical content with UploadBusyError.
    destination.parent.mkdir(exist_ok=True)
    try:
        destination.mkdir()
    except FileExistsError as error:
        raise UploadBusyError("This PDF is being uploaded; retry shortly") from error
    try:
        os.link(temporary_path, destination / filename)
    except BaseException:
        destination.rmdir()
        raise

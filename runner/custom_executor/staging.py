"""Safe retrieval and staging of project files from MongoDB GridFS."""

import io
import hashlib
import os
import shutil
import stat
import tempfile
import zipfile

from pathlib import Path, PurePosixPath
from typing import Any

from bson import ObjectId
from gridfs import GridFSBucket


MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_PROJECT_SIZE = 20 * 1024 * 1024
MAX_FILES = 100

ALLOWED_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx",
    ".json", ".yaml", ".yml", ".txt", ".md",
    ".toml", ".ini", ".zip",
}


class StagingError(Exception):
    """Raised when project files cannot be staged safely."""


def _safe_filename(filename: str) -> Path:
    if not filename or "\x00" in filename or "\\" in filename:
        raise StagingError("Invalid project filename.")

    path = PurePosixPath(filename)

    if (
        path.is_absolute()
        or len(path.parts) != 1
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise StagingError("Unsafe project file path.")

    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise StagingError("Unsupported project file type.")

    if path.name.lower() in {".env", "id_rsa", "id_ed25519"}:
        raise StagingError("Sensitive files cannot be staged.")

    return Path(path.name)


def _write_file(destination: Path, content: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW

    descriptor = os.open(destination, flags, 0o444)

    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(content)
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def _validate_zip(content: bytes) -> list[tuple[str, bytes]]:
    """Validate every ZIP member before returning any extracted content."""

    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise StagingError("Invalid ZIP archive.") from exc

    validated = []
    names = set()
    total_size = 0

    with archive:
        entries = archive.infolist()

        if len(entries) > MAX_FILES:
            raise StagingError("ZIP contains too many entries.")

        for item in entries:
            if item.is_dir():
                continue

            path = PurePosixPath(item.filename)
            mode = item.external_attr >> 16

            if (
                path.is_absolute()
                or len(path.parts) != 1
                or any(part in {"", ".", ".."} for part in path.parts)
                or stat.S_ISLNK(mode)
            ):
                raise StagingError("ZIP contains an unsafe file path.")

            filename = _safe_filename(item.filename)
            if filename.suffix.lower() == ".zip":
                raise StagingError("Nested ZIP archives are not allowed.")

            if filename.name in names:
                raise StagingError("ZIP contains duplicate filenames.")

            names.add(filename.name)

            if item.file_size > MAX_FILE_SIZE:
                raise StagingError("ZIP contains an oversized file.")

            if item.file_size > max(1, item.compress_size) * 100:
                raise StagingError("ZIP compression ratio is too high.")

            total_size += item.file_size

            if total_size > MAX_PROJECT_SIZE:
                raise StagingError("ZIP exceeds the project size limit.")

            data = archive.read(item)

            if len(data) != item.file_size:
                raise StagingError("ZIP file size validation failed.")

            validated.append((filename.name, data))

    return validated


def stage_project_files(
    db: Any,
    project_id: str,
    file_ids: list[str],
) -> Path:
    """Download explicitly selected GridFS files into a temporary directory."""

    if not file_ids or len(file_ids) > MAX_FILES:
        raise StagingError("Select between 1 and 100 project files.")

    if len(set(file_ids)) != len(file_ids):
        raise StagingError("Duplicate file IDs are not allowed.")

    bucket = GridFSBucket(db, bucket_name="project_uploads")
    staging_dir = Path(tempfile.mkdtemp(prefix="direly-stage-"))
    os.chmod(staging_dir, 0o755)
    written_names = set()
    validated_hashes = {}
    total_size = 0
    written_count = 0

    try:
        for file_id in file_ids:
            try:
                object_id = ObjectId(file_id)
                metadata = next(bucket.find({
                    "_id": object_id,
                    "metadata.projectId": project_id,
                }).limit(1), None)
            except Exception as exc:
                raise StagingError("Invalid or inaccessible project file.") from exc

            if metadata is None:
                raise StagingError("Project file was not found.")

            if metadata.length <= 0 or metadata.length > MAX_FILE_SIZE:
                raise StagingError("Project file has an invalid size.")

            filename = _safe_filename(metadata.filename)
            content = bucket.open_download_stream(object_id).read(MAX_FILE_SIZE + 1)

            if len(content) != metadata.length or len(content) > MAX_FILE_SIZE:
                raise StagingError("Project file size validation failed.")

            if filename.suffix.lower() == ".zip":
                extracted = _validate_zip(content)
                pending = extracted
            else:
                pending = [(filename.name, content)]

            for name, data in pending:
                if name in written_names:
                    raise StagingError("Duplicate filenames across project files.")

                written_count += 1
                total_size += len(data)

                if written_count > MAX_FILES:
                    raise StagingError("Project contains too many files.")

                if total_size > MAX_PROJECT_SIZE:
                    raise StagingError("Project exceeds the 20 MB staging limit.")

                written_names.add(name)
                validated_hashes[name] = hashlib.sha256(data).hexdigest()

        # Retrieve and validate files again before writing.
        written_again = set()
        actual_total = 0
        actual_count = 0

        for file_id in file_ids:
            object_id = ObjectId(file_id)
            metadata = next(bucket.find({
                "_id": object_id,
                "metadata.projectId": project_id,
            }).limit(1), None)

            if metadata is None:
                raise StagingError("Project file disappeared during staging.")

            if metadata.length <= 0 or metadata.length > MAX_FILE_SIZE:
                raise StagingError("Project file has an invalid size.")

            content = bucket.open_download_stream(object_id).read(
                MAX_FILE_SIZE + 1
            )

            if len(content) != metadata.length or len(content) > MAX_FILE_SIZE:
                raise StagingError("Project file changed during staging.")

            if metadata.filename.lower().endswith(".zip"):
                pending = _validate_zip(content)
            else:
                filename = _safe_filename(metadata.filename)
                pending = [(filename.name, content)]

            for name, data in pending:
                actual_count += 1
                actual_total += len(data)

                if name in written_again:
                    raise StagingError("Duplicate filenames during staging.")

                if actual_count > MAX_FILES or actual_total > MAX_PROJECT_SIZE:
                    raise StagingError("Project exceeds staging limits.")

                written_again.add(name)
                if validated_hashes.get(name) != hashlib.sha256(data).hexdigest():
                    raise StagingError("Project file contents changed during staging.")
                _write_file(staging_dir / name, data)

        if written_again != written_names:
            raise StagingError("Project file set changed during staging.")

        if not (staging_dir / "main.py").is_file():
            raise StagingError("Upload a main.py file as the project entrypoint.")

        return staging_dir

    except Exception:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise

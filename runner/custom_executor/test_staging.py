import io
import zipfile

import pytest

from runner.custom_executor.staging import (
    StagingError,
    _safe_filename,
    _validate_zip,
)


def make_zip(filename, content=b"print('hello')"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(filename, content)
    return buffer.getvalue()


def test_valid_python_file():
    result = _validate_zip(make_zip("main.py"))
    assert len(result) == 1
    assert result[0][0] == "main.py"


@pytest.mark.parametrize(
    "filename",
    ["../main.py", "/main.py", "folder/main.py", ".env", "secret.exe"],
)
def test_rejects_unsafe_filenames(filename):
    with pytest.raises(StagingError):
        _safe_filename(filename)


def test_rejects_zip_path_traversal():
    with pytest.raises(StagingError):
        _validate_zip(make_zip("../outside.py"))


def test_rejects_unsupported_extension():
    with pytest.raises(StagingError):
        _validate_zip(make_zip("malware.exe"))


def test_rejects_duplicate_zip_filenames():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("main.py", "print(1)")
        archive.writestr("main.py", "print(2)")

    with pytest.raises(StagingError):
        _validate_zip(buffer.getvalue())


def test_rejects_oversized_zip_member():
    with pytest.raises(StagingError):
        _validate_zip(make_zip("large.py", b"x" * (10 * 1024 * 1024 + 1)))

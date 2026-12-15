import json
import subprocess
from unittest.mock import MagicMock

import pytest

from runner.custom_executor.service import (
    ExecutionError,
    execute_python_project,
)


def make_process(stdout, stderr=b"", returncode=0):
    process = MagicMock()
    process.stdin = MagicMock()
    process.stdout = MagicMock()
    process.stderr = MagicMock()
    process.returncode = returncode

    process.stdout.read.side_effect = [stdout, b""]
    process.stderr.read.side_effect = [stderr, b""]
    process.poll.return_value = returncode

    return process


def mock_docker_cleanup(monkeypatch):
    original_run = subprocess.run

    def fake_run(command, **kwargs):
        if command[:3] == ["docker", "rm", "-f"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        return original_run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake_run)


def test_rejects_missing_main_py(tmp_path):
    with pytest.raises(ExecutionError, match="main.py"):
        execute_python_project(tmp_path)


def test_successful_docker_execution(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text('print("hello")')

    response = {
        "success": True,
        "stdout": "hello\n",
        "stderr": "",
        "error": None,
    }
    process = make_process(json.dumps(response).encode())

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: process)
    mock_docker_cleanup(monkeypatch)

    result = execute_python_project(tmp_path)

    assert result["success"] is True
    assert result["stdout"] == "hello\n"
    assert "latencyMs" in result
    process.stdin.write.assert_called_once()


def test_handles_invalid_worker_json(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text('print("hello")')

    process = make_process(b"not-json")

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: process)
    mock_docker_cleanup(monkeypatch)

    with pytest.raises(ExecutionError, match="invalid JSON"):
        execute_python_project(tmp_path)


def test_handles_execution_timeout(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text('print("hello")')

    process = make_process(b"")
    def fake_wait(timeout=None):
        if timeout is not None:
            raise subprocess.TimeoutExpired(["docker"], timeout)
        return None

    process.wait.side_effect = fake_wait
    process.poll.return_value = 0

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: process)
    mock_docker_cleanup(monkeypatch)

    with pytest.raises(ExecutionError, match="10-second"):
        execute_python_project(tmp_path)

    process.kill.assert_called_once()

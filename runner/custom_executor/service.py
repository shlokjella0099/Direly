"""Bounded Docker orchestration for custom Python project execution."""

import json
import subprocess
import threading
import time
import uuid

from pathlib import Path
from typing import Any

WORKER_IMAGE = "direly-python-worker:latest"
EXECUTION_TIMEOUT_SECONDS = 10
MAX_OUTPUT_BYTES = 10_000
MAX_INPUT_BYTES = 100_000
MAX_WORKER_RESPONSE_BYTES = 30_000


class ExecutionError(Exception):
    """Raised when custom project execution cannot be completed."""


class BoundedCapture:
    """Drain a process stream while retaining only a bounded amount."""

    def __init__(self, limit: int):
        self.limit = limit
        self.data = bytearray()
        self.overflow = False

    def drain(self, stream) -> None:
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break

                remaining = self.limit - len(self.data)
                if remaining > 0:
                    self.data.extend(chunk[:remaining])

                if len(chunk) > remaining:
                    self.overflow = True
        finally:
            stream.close()


def execute_python_project(
    project_dir: Path,
    test_input: Any = None,
) -> dict[str, Any]:
    """Execute a staged Python project with JSON input in Docker."""

    project_dir = project_dir.resolve()
    entrypoint = project_dir / "main.py"

    if not entrypoint.is_file():
        raise ExecutionError("Project entrypoint main.py was not found.")

    if test_input is None:
        test_input = {}

    try:
        input_json = json.dumps(test_input)
    except (TypeError, ValueError) as exc:
        raise ExecutionError("Test input must be valid JSON data.") from exc

    input_bytes = input_json.encode("utf-8")
    if len(input_bytes) > MAX_INPUT_BYTES:
        raise ExecutionError("Test input exceeds the 100 KB limit.")

    container_name = f"direly-run-{uuid.uuid4().hex[:16]}"

    command = [
        "docker",
        "run",
        "-i",
        "--name", container_name,
        "--network", "none",
        "--read-only",
        "--memory=256m",
        "--cpus=0.5",
        "--pids-limit=64",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user", "10001:10001",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
        "--mount",
        f"type=bind,source={project_dir},target=/workspace/project,readonly",
        WORKER_IMAGE,
    ]

    process = None
    started = time.monotonic()

    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
        )

        stdout_capture = BoundedCapture(MAX_WORKER_RESPONSE_BYTES)
        stderr_capture = BoundedCapture(MAX_OUTPUT_BYTES)

        stdout_thread = threading.Thread(
            target=stdout_capture.drain,
            args=(process.stdout,),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=stderr_capture.drain,
            args=(process.stderr,),
            daemon=True,
        )

        stdout_thread.start()
        stderr_thread.start()

        try:
            process.stdin.write(input_bytes)
            process.stdin.close()
        except (BrokenPipeError, OSError):
            if process.poll() is None:
                raise ExecutionError("Could not send input to the isolated worker.")

        try:
            process.wait(timeout=EXECUTION_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.wait()
            raise ExecutionError(
                "Project execution exceeded the 10-second limit."
            ) from exc

        stdout_thread.join(timeout=2)
        stderr_thread.join(timeout=2)

        if stdout_thread.is_alive() or stderr_thread.is_alive():
            raise ExecutionError("Could not finish collecting worker output.")

        if stdout_capture.overflow:
            raise ExecutionError("Worker response exceeded the output limit.")

        if process.returncode != 0 and not stdout_capture.data:
            raise ExecutionError("The isolated worker failed to execute.")

        try:
            result = json.loads(stdout_capture.data.decode("utf-8").strip())
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ExecutionError("Worker returned invalid JSON.") from exc

        if not isinstance(result, dict) or "success" not in result:
            raise ExecutionError("Worker returned an invalid result structure.")

        result["latencyMs"] = round(
            (time.monotonic() - started) * 1000
        )
        result["stdout"] = str(result.get("stdout", ""))[-MAX_OUTPUT_BYTES:]
        result["stderr"] = str(result.get("stderr", ""))[-MAX_OUTPUT_BYTES:]

        if stderr_capture.data:
            docker_stderr = stderr_capture.data.decode("utf-8", errors="replace")
            result["dockerStderr"] = docker_stderr[-MAX_OUTPUT_BYTES:]

        if stderr_capture.overflow:
            result["dockerStderrTruncated"] = True

        return result

    except FileNotFoundError as exc:
        raise ExecutionError("Docker executable was not found.") from exc

    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
                process.wait()

        try:
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
                shell=False,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            pass

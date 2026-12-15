import json
import os
import runpy
import sys
import traceback

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO


MAX_INPUT_BYTES = 100_000
MAX_OUTPUT_BYTES = 10_000


def main():
    result = {
        "success": False,
        "output": None,
        "stdout": "",
        "stderr": "",
        "error": None,
    }

    output = StringIO()
    errors = StringIO()

    try:
        raw_input = sys.stdin.read(MAX_INPUT_BYTES + 1)

        if len(raw_input.encode("utf-8")) > MAX_INPUT_BYTES:
            raise ValueError("Test input exceeds the 100 KB limit.")

        test_input = json.loads(raw_input)

        os.environ["DIRELY_INPUT"] = json.dumps(test_input)
        target = "/workspace/project/main.py"

        if not os.path.isfile(target):
            raise FileNotFoundError("Project entrypoint main.py was not found.")

        with redirect_stdout(output), redirect_stderr(errors):
            runpy.run_path(target, run_name="__main__")

        program_output = output.getvalue().strip()

        if len(program_output.encode("utf-8")) > MAX_OUTPUT_BYTES:
            raise ValueError("Program output exceeds the 10 KB limit.")

        try:
            result["output"] = json.loads(program_output)
        except json.JSONDecodeError:
            result["output"] = program_output

        result["success"] = True

    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        errors.write(traceback.format_exc())

    result["stdout"] = output.getvalue()[-MAX_OUTPUT_BYTES:]
    result["stderr"] = errors.getvalue()[-MAX_OUTPUT_BYTES:]

    print(json.dumps(result))


if __name__ == "__main__":
    main()

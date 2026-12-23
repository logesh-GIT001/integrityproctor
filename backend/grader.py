"""Grades coding answers without ever running them inside this server.

Candidate code is untrusted. If CODE_RUNNER_URL points to an isolated,
self-hosted Piston server (https://github.com/engineer-man/piston), answers are
graded there. Otherwise they wait for a reviewer to mark them in the dashboard.
"""
import json
import os
import re
import secrets
from typing import Optional

import httpx

MAX_CODE_LENGTH = 20_000

_HARNESS = """import contextlib, io, json, sys
marker, name = {marker!r}, {name!r}
cases = json.load(open("cases.json"))
results = []
with contextlib.redirect_stdout(io.StringIO()):
    import solution
    for args in cases:
        results.append(getattr(solution, name)(*args))
print(marker + json.dumps(results))
"""


def function_name(sample_code: Optional[str]) -> Optional[str]:
    match = re.search(r"^\s*def\s+([A-Za-z_]\w*)\s*\(", sample_code or "", re.MULTILINE)
    return match.group(1) if match else None


def grade_code(code: Optional[str], sample_code: Optional[str], test_cases_json: Optional[str]) -> Optional[bool]:
    """True or False once graded, or None when a person has to review it."""
    if not code or not code.strip() or code.strip() == (sample_code or "").strip():
        return False
    runner = os.getenv("CODE_RUNNER_URL")
    name = function_name(sample_code)
    cases = json.loads(test_cases_json) if test_cases_json else []
    if not runner or not name or not cases:
        return None

    marker = secrets.token_hex(16)
    # Expected results stay here, so the submission cannot read or fake them.
    files = [
        {"name": "main.py", "content": _HARNESS.format(marker=marker, name=name)},
        {"name": "solution.py", "content": code},
        {"name": "cases.json", "content": json.dumps([case.get("args", []) for case in cases])},
    ]
    try:
        response = httpx.post(
            f"{runner.rstrip('/')}/api/v2/execute",
            json={"language": "python", "version": "*", "files": files, "run_timeout": 3000},
            timeout=15.0,
        )
        response.raise_for_status()
        output = response.json()["run"]["stdout"] or ""
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        print(f"Code runner unavailable: {type(error).__name__}")
        return None

    line = next((item for item in output.splitlines() if item.startswith(marker)), None)
    if line is None:
        return False
    try:
        return json.loads(line[len(marker):]) == [case.get("expected") for case in cases]
    except ValueError:
        return False

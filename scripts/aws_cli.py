"""Use the caller's AWS CLI configuration for every service, including emulator runs."""

from pathlib import Path
import json
import subprocess
import time


REGION = (Path(__file__).resolve().parents[1] / "infra/region.txt").read_text().strip()


def aws(*args, capture_errors=False, timeout=300):
    output = subprocess.check_output(
        ["aws", "--region", REGION, "--no-cli-pager", "--output", "json", *args],
        text=True,
        timeout=timeout,
        stderr=subprocess.PIPE if capture_errors else None,
    )
    return json.loads(output) if output.strip() else None


def wait_for(check, description, timeout=1800, interval=10):
    deadline = time.monotonic() + timeout
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() >= deadline:
            raise TimeoutError(description)
        time.sleep(interval)

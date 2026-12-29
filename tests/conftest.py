import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

HARNESS = Path(__file__).parent / "app_harness.js"


@pytest.fixture(scope="session")
def run_app() -> Callable[..., Any]:
    """Run one command of ``app_harness.js`` under Node.js and return its result."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not on PATH: the browser-side code is not tested")

    def run(command: str, **request: object) -> Any:
        result = subprocess.run(
            [node, str(HARNESS), command],
            input=json.dumps(request),
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    return run

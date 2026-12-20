"""Each module imports on its own in a fresh interpreter, as the container imports `arm_backend.main` at start-up.

Inside the suite most modules are already loaded by earlier tests, so an import cycle that only bites in one load
order (identity -> metadata -> identity) passes every test and still stops the backend from starting.
"""

import os
import subprocess
import sys

import pytest

# Both ends of the identity <-> metadata imports, and the entry point the container runs.
_MODULES = (
    "arm_backend.main",
    "arm_backend.identity.sources.label_parser",
    "arm_backend.identity.sources.registry",
    "arm_backend.metadata",
    "arm_backend.metadata.dispatcher",
)


@pytest.mark.parametrize("module", _MODULES)
def test_the_module_imports_in_a_fresh_interpreter(module: str) -> None:
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+asyncpg://arm:arm@localhost/arm",
        "ARM_SERVICE_TOKEN": "cold-import-test",
    }
    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"], env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr[-2000:]

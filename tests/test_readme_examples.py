"""Contract tests for the executable README examples."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
README = PROJECT / "README.md"


def _section(start: str, end: str) -> str:
    return README.read_text().split(start, 1)[1].split(end, 1)[0]


def _verified_examples_section() -> str:
    return _section("## Verified Examples", "## Usage Examples (MCP Server Mode)")


def test_verified_examples_use_maintained_scripts():
    section = _verified_examples_section()

    assert "scripts/coda_model_training.py" in section
    assert "scripts/coda_model_inference.py" in section
    assert "scripts/coda_sequence_generation.py" in section
    assert "examples/scripts/model_training.py" not in section
    assert "examples/scripts/model_inference.py" not in section
    assert "examples/scripts/sequence_generation.py" not in section


def test_documented_wrapper_and_validation_example_run():
    env = os.environ.copy()
    env["CODA_BODA_PYTHON"] = sys.executable
    wrapper = PROJECT / "examples" / "run_with_env.sh"

    version = subprocess.run(
        ["bash", str(wrapper), "--version"],
        cwd=PROJECT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert version.returncode == 0, version.stderr
    assert "Python" in version.stdout

    validation = subprocess.run(
        [
            "bash",
            str(wrapper),
            "-c",
            (
                "import pandas as pd\n"
                "df = pd.read_csv('examples/data/training/minimal_train.tsv', "
                "sep='\\t')\n"
                "print(len(df), len(df.columns))\n"
            ),
        ],
        cwd=PROJECT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert validation.returncode == 0, validation.stderr
    assert validation.stdout.strip() == "8 12"


def test_mcp_python_examples_use_async_client_contract():
    usage = _section("## Usage Examples (MCP Server Mode)", "## Available MCP Tools")

    assert "await client.call_tool(" in usage
    assert "asyncio.sleep" in usage
    assert "for _ in range(" in usage
    assert 'submitted["job_id"]' not in usage
    assert 'submitted.data["job_id"]' in usage


def test_quick_test_and_development_examples_use_correct_environment():
    quick_test = _section("### 2. Quick Test", "### 3. Example Usage")
    development = _section("## Development", "## Contributing")

    assert "./env/bin/python test_server.py" in quick_test
    assert "run_with_env.sh test_server.py" not in quick_test
    assert "examples/scripts/model_training.py" not in development
    assert "scripts/coda_model_training.py" in development

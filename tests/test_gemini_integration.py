"""Opt-in host-client integration test for the actual Gemini CLI."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT = Path(__file__).resolve().parents[1]
SERVER_PYTHON = Path(
    os.environ.get(
        "CODA_MCP_PYTHON",
        "/data1024/macromnex/runtime/coda_mcp/venv-mcp/bin/python",
    )
)


pytestmark = pytest.mark.skipif(
    shutil.which("gemini") is None
    or os.environ.get("CODA_RUN_HOST_CLI_TESTS") != "1",
    reason="set CODA_RUN_HOST_CLI_TESTS=1 to exercise Gemini CLI",
)


def test_gemini_tool_execution(tmp_path):
    name = f"coda_test_{os.getpid()}"
    config = tmp_path / "gemini"
    config.mkdir()
    env = {
        **os.environ,
        "GEMINI_CLI_HOME": str(config),
        "CODA_JOBS_DIR": str(tmp_path / "jobs"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        added = subprocess.run(
            [
                "gemini",
                "mcp",
                "add",
                "--scope",
                "user",
                "--trust",
                name,
                "--",
                str(SERVER_PYTHON),
                str(PROJECT / "src/server.py"),
            ],
            cwd=PROJECT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert added.returncode == 0, added.stderr

        result = subprocess.run(
            [
                "gemini",
                "--skip-trust",
                "-p",
                (
                    f"Use get_coda_info from the {name} MCP server and return "
                    "only the JSON result."
                ),
            ],
            cwd=PROJECT,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert "K562" in result.stdout
    finally:
        subprocess.run(
            ["gemini", "mcp", "remove", name],
            cwd=PROJECT,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

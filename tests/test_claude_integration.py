"""Opt-in host-client integration test for the actual Claude Code CLI."""

from __future__ import annotations

import json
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
HOST_SETTINGS = Path(
    os.environ.get("CODA_CLAUDE_SETTINGS", "/root/.claude/settings.json")
)


pytestmark = pytest.mark.skipif(
    shutil.which("claude") is None
    or os.environ.get("CODA_RUN_HOST_CLI_TESTS") != "1",
    reason="set CODA_RUN_HOST_CLI_TESTS=1 to exercise Claude Code",
)


def test_claude_tool_execution(tmp_path):
    config = tmp_path / "claude"
    config.mkdir()
    env = {
        **os.environ,
        "CLAUDE_CONFIG_DIR": str(config),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CODA_JOBS_DIR": str(tmp_path / "jobs"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    user_config = {
        "mcpServers": {
            "coda_host_test": {
                "type": "stdio",
                "command": str(SERVER_PYTHON),
                "args": [str(PROJECT / "src" / "server.py")],
                "env": {
                    "CODA_JOBS_DIR": str(tmp_path / "jobs"),
                    "TMPDIR": str(tmp_path),
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
            }
        }
    }
    if HOST_SETTINGS.is_file():
        settings = json.loads(HOST_SETTINGS.read_text())
        if isinstance(settings.get("env"), dict):
            (config / "settings.json").write_text(
                json.dumps({"env": settings["env"]}, indent=2) + "\n"
            )
            (config / "settings.json").chmod(0o600)
    (config / ".claude.json").write_text(
        json.dumps(user_config, indent=2) + "\n"
    )

    result = subprocess.run(
        [
            "claude",
            "-p",
            (
                "Use the coda_host_test MCP server tool get_coda_info. "
                "Return only the JSON tool result."
            ),
            "--permission-mode",
            "auto",
            "--allowedTools",
            "mcp__coda_host_test__get_coda_info",
            "--output-format",
            "json",
            "--no-session-persistence",
        ],
        cwd=PROJECT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["is_error"] is False
    tool_result = json.loads(payload["result"])
    assert tool_result["status"] == "success"
    assert tool_result["coda_info"]["cell_types"]["0"] == "K562"

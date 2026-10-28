"""Black-box MCP stdio tests for the repaired tool contracts."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import PythonStdioTransport


PROJECT = Path(__file__).resolve().parents[1]


async def _exercise(project: Path, temp_root: Path):
    log_file = temp_root / "server.stderr.log"
    env = os.environ.copy()
    env.update(
        {
            "TMPDIR": str(temp_root),
            "CODA_JOBS_DIR": str(temp_root / "jobs"),
            "CODA_SCRIPT_PYTHON": sys.executable,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    transport = PythonStdioTransport(
        project / "src" / "server.py",
        env=env,
        cwd=str(project),
        python_cmd=sys.executable,
        log_file=log_file,
    )
    async with Client(transport, timeout=120) as client:
        tools = await client.list_tools()
        assert len(tools) == 13

        validation = await client.call_tool(
            "validate_dna_sequences",
            {"sequences": ["ATCGATCG", "INVALID123"]},
        )
        assert validation.data["status"] == "success"
        assert validation.data["valid_sequences"] == 1
        assert validation.data["invalid_sequences"] == 1

        generation = await client.call_tool(
            "generate_dna_sequences",
            {
                "algorithm": "MockGeneration",
                "length": 20,
                "n_proposals": 2,
                "energy_threshold": 10,
                "output_file": str(temp_root / "sync.csv"),
            },
        )
        assert generation.data["status"] == "success"
        assert len(generation.data["sequences"]) == 2

        submitted = await client.call_tool(
            "submit_dna_sequence_generation",
            {
                "algorithm": "MockGeneration",
                "length": 20,
                "n_proposals": 2,
                "energy_threshold": 10,
                "output_dir": str(temp_root / "async"),
            },
        )
        job_id = submitted.data["job_id"]
        assert len(job_id) == 8
        status = None
        for _ in range(100):
            status = await client.call_tool(
                "get_job_status", {"job_id": job_id}
            )
            if status.data["status"] in {"completed", "failed", "cancelled"}:
                break
            await asyncio.sleep(0.1)
        assert status.data["status"] == "completed", status.data
        result = await client.call_tool("get_job_result", {"job_id": job_id})
        assert result.data["status"] == "success"
        assert result.data["result"]["status"] == "success"
        assert len(result.data["output_files"]) == 2

        traversal = await client.call_tool(
            "get_job_log",
            {"job_id": "../../../tmp/coda_mcp/security/traversal/outside"},
        )
        assert traversal.data["status"] == "error"
        assert "invalid" in traversal.data["error"].lower()


def test_mcp_stdio_contracts(tmp_path):
    asyncio.run(_exercise(PROJECT, tmp_path))

"""Regression tests for the approved coda_mcp P0/P1 audit findings."""

import asyncio
import io
import json
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest


PROJECT = Path(__file__).resolve().parents[1]
MAIN_PYTHON = Path(sys.executable)

sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))
sys.path.insert(0, str(PROJECT / "scripts"))


def test_real_training_does_not_fallback_to_mock(tmp_path, monkeypatch):
    from scripts import coda_model_training

    data = tmp_path / "train.tsv"
    data.write_text(
        "sequence\tchr\tdata_project\tK562_log2FC\tHepG2_log2FC\t"
        "SKNSH_log2FC\tK562_lfcSE\tHepG2_lfcSE\tSKNSH_lfcSE\n"
        + "ACGT" * 50
        + "\tchr1\tUKBB\t0.1\t0.2\t0.3\t0.1\t0.1\t0.1\n"
    )
    monkeypatch.setattr(
        coda_model_training,
        "setup_boda_environment",
        lambda: {"available": False, "error": "missing boda"},
    )
    result = coda_model_training.run_coda_training(
        data_file=data,
        output_dir=tmp_path / "out",
        training_mode="real",
        max_epochs=1,
    )

    assert result["status"] == "error"
    assert "mock" not in result.get("training_mode", "")
    assert not (tmp_path / "out" / "mock_model.pt").exists()


def test_sync_generation_returns_structured_cli_result(tmp_path):
    script = PROJECT / "scripts" / "coda_sequence_generation.py"
    completed = subprocess.run(
        [
            str(MAIN_PYTHON),
            str(script),
            "--algorithm",
            "MockGeneration",
            "--length",
            "20",
            "--n-proposals",
            "2",
            "--output",
            str(tmp_path / "generated.csv"),
            "--energy-threshold",
            "10",
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=PROJECT,
    )

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["status"] == "success"
    assert len(payload["sequences"]) == 2
    assert payload["metadata"]["algorithm"] == "MockGeneration"


def test_real_generation_fails_closed_without_boda(tmp_path, monkeypatch):
    from scripts import coda_sequence_generation

    monkeypatch.setattr(
        coda_sequence_generation,
        "setup_boda_environment",
        lambda: {
            "available": False,
            "generators_available": False,
            "error": "missing boda",
        },
    )
    model = tmp_path / "model.tar.gz"
    model.write_bytes(b"not-used")
    result = coda_sequence_generation.run_coda_generation(
        model_path=model,
        algorithm="FastSeqProp",
        length=20,
        n_proposals=1,
    )

    assert result["status"] == "error"
    assert result["metadata"]["algorithm"] == "FastSeqProp"


def test_real_generation_rejects_unsupported_length(tmp_path, monkeypatch):
    from scripts import coda_sequence_generation

    model = tmp_path / "model.tar.gz"
    model.write_bytes(b"not-used")
    monkeypatch.setattr(
        coda_sequence_generation,
        "setup_boda_environment",
        lambda: {
            "available": True,
            "generators_available": True,
        },
    )

    result = coda_sequence_generation.run_coda_generation(
        model_path=model,
        algorithm="FastSeqProp",
        length=60,
        n_proposals=1,
    )

    assert result["status"] == "error"
    assert "200" in result["message"]


def test_inference_accepts_upstream_model_object(monkeypatch, tmp_path):
    import numpy as np
    import torch

    from scripts import coda_model_inference

    class FakeModel:
        def eval(self):
            return self

        def to(self, device):
            return self

        def parameters(self):
            return iter([torch.zeros(1, requires_grad=True)])

        def __call__(self, batch):
            return torch.zeros((batch.shape[0], 3))

    model_file = tmp_path / "model.tar.gz"
    model_file.write_bytes(b"fixture")
    monkeypatch.setattr(
        coda_model_inference,
        "setup_boda_environment",
        lambda: {
            "available": True,
            "load_model": lambda path: FakeModel(),
            "dna2tensor": lambda seq: torch.ones(4, len(seq)),
            "FlankBuilder": object,
            "utils": None,
            "constants": None,
            "model": None,
        },
    )
    monkeypatch.setattr(
        coda_model_inference,
        "load_model_safely",
        lambda env, path: FakeModel(),
    )
    monkeypatch.setattr(
        coda_model_inference,
        "pad_sequence",
        lambda sequence, length, env=None: sequence.ljust(length, "A"),
    )
    monkeypatch.setattr(
        coda_model_inference,
        "reverse_complement",
        lambda batch, env=None: batch,
    )

    result = coda_model_inference.run_coda_inference(
        model_path=model_file,
        sequences=["A" * 600],
    )

    assert result["status"] == "success"
    assert result["statistics"]["prediction_shape"] == [1, 3]


def test_validate_sequences_uses_dict_contract():
    from src.server import validate_dna_sequences

    result = validate_dna_sequences.fn(["ATCGATCG", "INVALID123"])

    assert result["status"] == "success"
    assert result["valid_sequences"] == 1
    assert result["invalid_sequences"] == 1


def test_batch_prediction_uses_real_script(tmp_path, monkeypatch):
    import src.server as server

    captured = {}
    model = tmp_path / "model.tar.gz"
    model.write_bytes(b"fixture")
    inputs = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for item in inputs:
        item.write_text("ACGT" * 50 + "\n")

    def fake_submit(**kwargs):
        captured.update(kwargs)
        return {"status": "submitted", "job_id": "deadbeef"}

    monkeypatch.setattr(server.job_manager, "submit_job", fake_submit)
    result = server.submit_batch_dna_prediction.fn(
        input_files=[str(item) for item in inputs],
        model_path=str(model),
        output_dir=str(tmp_path / "out"),
    )

    assert result["status"] == "submitted"
    assert Path(captured["script_path"]).name == "coda_batch_prediction.py"
    assert captured["expected_outputs"]


def test_empty_job_artifacts_are_not_success(tmp_path):
    from src.jobs.manager import JobManager

    script = tmp_path / "noop.py"
    script.write_text("raise SystemExit(0)\n")
    manager = JobManager(tmp_path / "jobs")
    submitted = manager.submit_job(
        str(script),
        {},
        expected_outputs=[],
        interpreter=str(MAIN_PYTHON),
    )
    for _ in range(100):
        status = manager.get_job_status(submitted["job_id"])
        if status.get("status") in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)

    result = manager.get_job_result(submitted["job_id"])
    assert result["status"] == "error"
    assert (
        "artifact" in result["error"].lower()
        or "artifact" in status.get("error", "").lower()
    )


@pytest.mark.parametrize(
    "job_id",
    [
        "../../../tmp/coda_mcp/security/traversal/outside",
        "/data1024/macromnex/tmp/coda_mcp/security/traversal/outside",
        "../outside",
        "not-a-job-id",
    ],
)
def test_job_lookup_rejects_paths_and_non_uuid_ids(tmp_path, job_id):
    from src.jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    status = manager.get_job_status(job_id)
    log = manager.get_job_log(job_id)

    assert status["status"] == "error"
    assert log["status"] == "error"
    assert "invalid" in status["error"].lower()


def test_output_path_rejects_symlink_escape(tmp_path):
    from scripts.lib.path_utils import validate_output_file

    victim = tmp_path / "victim.txt"
    victim.write_text("original")
    link = tmp_path / "result.csv"
    link.symlink_to(victim)

    with pytest.raises(ValueError, match="symlink"):
        validate_output_file(link, allowed_root=tmp_path)


def test_model_archive_rejects_path_traversal(tmp_path):
    from scripts.lib.path_utils import validate_model_archive

    archive = tmp_path / "bad.tar.gz"
    with tarfile.open(archive, "w:gz") as handle:
        data = b"escaped\n"
        info = tarfile.TarInfo("../escaped.txt")
        info.size = len(data)
        handle.addfile(info, io.BytesIO(data))

    with pytest.raises(ValueError, match="unsafe"):
        validate_model_archive(archive)


def test_prediction_failure_leaves_no_temp_sequence_file(tmp_path, monkeypatch):
    import src.server as server

    temp_root = tmp_path / "tmp"
    temp_root.mkdir()
    monkeypatch.setenv("TMPDIR", str(temp_root))
    monkeypatch.setattr(
        server,
        "_run_script",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("injected")),
    )

    result = server.predict_dna_activity.fn(
        sequences=["ATCG" * 20],
        model_path="/does/not/exist",
    )

    assert result["status"] == "error"
    assert list(temp_root.iterdir()) == []


def test_job_manager_uses_absolute_interpreter_and_gpu_wrapper(tmp_path):
    from src.jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    command = manager._build_command(
        script_path=tmp_path / "script.py",
        args={"length": 20},
        gpu=True,
        interpreter="/data1024/runtime/python3.7/bin/python",
    )

    assert Path(command[0]).is_absolute()
    assert Path(command[0]).name.startswith("python")
    assert "with_gpu.py" in " ".join(command)
    assert "/data1024/runtime/python3.7/bin/python" in command
    assert "python" not in command[0:1]


def test_gpu_command_is_accepted_by_scheduler_parser(tmp_path):
    import importlib.util

    from src.jobs.manager import JobManager

    scheduler_path = Path("/data1024/macromnex/runtime/gpu/with_gpu.py")
    spec = importlib.util.spec_from_file_location("coda_with_gpu", scheduler_path)
    scheduler = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = scheduler
    spec.loader.exec_module(scheduler)

    manager = JobManager(tmp_path / "jobs")
    command = manager._build_command(
        script_path=tmp_path / "script.py",
        args={"length": 20},
        gpu=True,
        interpreter=str(MAIN_PYTHON),
    )

    parsed = scheduler.build_parser().parse_args(command[2:])
    assert parsed.priority == "P0"
    assert parsed.profile == "coda_mcp"
    assert parsed.command[:2] == [
        "--",
        str(MAIN_PYTHON),
    ]
    assert parsed.command[-2:] == [
        "--length",
        "20",
    ]


def test_gpu_command_uses_interpreter_inside_scheduler_command(tmp_path):
    from src.jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    command = manager._build_command(
        script_path=tmp_path / "script.py",
        args={"length": 20},
        gpu=True,
        interpreter=str(MAIN_PYTHON),
    )

    separator = command.index("--")
    assert command[separator + 1] == str(MAIN_PYTHON)
    assert command[separator + 2] == str(tmp_path / "script.py")


def test_mock_training_works_with_documented_dummy_fixture(tmp_path):
    from scripts import coda_model_training

    data = tmp_path / "dummy.tsv"
    data.write_text(
        "Sequence\tRandom/Fake Score\n" + ("ACGT" * 50) + "\t0.2\n"
    )
    result = coda_model_training.run_coda_training(
        data_file=data,
        output_dir=tmp_path / "out",
        training_mode="mock",
        max_epochs=1,
        sequence_column="Sequence",
    )

    assert result["status"] == "success"
    assert result["training_mode"] == "mock"


def test_legacy_gemini_test_is_importable():
    source = PROJECT / "tests" / "test_gemini_integration.py"
    completed = subprocess.run(
        [str(MAIN_PYTHON), "-m", "py_compile", str(source)],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_setup_documents_pinned_upstream_and_uses_script_relative_paths():
    setup = (PROJECT / "quick_setup.sh").read_text()
    wrapper = (PROJECT / "examples" / "run_with_env.sh").read_text()
    readme = (PROJECT / "README.md").read_text()

    assert "d74deca7a754f98f5dfefc1fd3f4506fed764947" in setup
    assert "pip install -e" in setup
    assert "SCRIPT_DIR" in wrapper
    assert "d74deca7a754f98f5dfefc1fd3f4506fed764947" in readme


def test_wrapper_remains_executable():
    wrapper = PROJECT / "examples" / "run_with_env.sh"
    mode = subprocess.run(
        ["git", "ls-files", "-s", str(wrapper.relative_to(PROJECT))],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert mode.startswith("100755 ")


def test_gpu_cli_wrapper_uses_exclusive_scheduler():
    wrapper = PROJECT / "examples" / "run_gpu_with_env.sh"
    source = wrapper.read_text()

    assert "CODA_GPU_SCHEDULER_ACTIVE=1" in source
    assert "--project coda_mcp" in source
    assert 'PROFILE="${CODA_GPU_PROFILE:-coda_mcp}"' in source
    assert '--profile "$PROFILE"' in source
    assert "--priority P0" in source
    assert "with_gpu.py" in source
    completed = subprocess.run(
        ["bash", "-n", str(wrapper)],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    readme = (PROJECT / "README.md").read_text()
    assert "run_gpu_with_env.sh" in readme


def test_shipped_training_fixture_matches_upstream_schema():
    from scripts import coda_model_training

    fixture = PROJECT / "examples" / "data" / "training" / "minimal_train.tsv"
    result = coda_model_training.validate_training_data(
        fixture,
        require_schema=True,
    )

    assert result["status"] == "success"
    assert result["valid_sequences"] > 0
    assert result["missing_required_columns"] == []


def test_job_lookup_rejects_symlinked_job_directory(tmp_path):
    from src.jobs.manager import JobManager

    jobs = tmp_path / "jobs"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "metadata.json").write_text(
        json.dumps(
            {
                "job_id": "deadbeef",
                "job_name": "outside",
                "script": "x",
                "args": {},
                "status": "completed",
                "submitted_at": None,
                "started_at": None,
                "completed_at": None,
                "error": None,
                "expected_outputs": [],
            }
        )
    )
    (outside / "job.log").write_text("outside log\n")
    jobs.mkdir()
    (jobs / "deadbeef").symlink_to(outside, target_is_directory=True)
    manager = JobManager(jobs)

    status = manager.get_job_status("deadbeef")
    log = manager.get_job_log("deadbeef")
    assert status["status"] == "error"
    assert log["status"] == "error"


def test_model_checkpoint_untrusted_global_is_rejected(tmp_path):
    import pickle

    from scripts.lib.boda_runtime import load_model_safely

    marker = tmp_path / "executed"
    archive = tmp_path / "unsafe.tar.gz"

    class Exploit:
        def __reduce__(self):
            return (os.system, (f"touch {marker}",))

    checkpoint_dir = tmp_path / "artifacts"
    checkpoint_dir.mkdir()
    (checkpoint_dir / "torch_checkpoint.pt").write_bytes(
        pickle.dumps(Exploit(), protocol=4)
    )
    with tarfile.open(archive, "w:gz") as handle:
        handle.add(checkpoint_dir, arcname="artifacts")

    with pytest.raises(ValueError, match="unsafe"):
        load_model_safely(
            {"available": True, "boda": None, "utils": None},
            archive,
        )
    assert not marker.exists()


def test_gpu_model_loading_requires_scheduler_context(tmp_path, monkeypatch):
    import torch

    from scripts.lib import boda_runtime

    monkeypatch.delenv("CODA_GPU_SCHEDULER_ACTIVE", raising=False)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    archive = tmp_path / "model.tar.gz"
    archive.write_bytes(b"fixture")

    with pytest.raises(RuntimeError, match="with_gpu.py"):
        boda_runtime.load_model_safely(
            {"available": True, "boda": None, "utils": None},
            archive,
        )


def test_async_gpu_job_reaches_scheduler_and_script(tmp_path):
    import importlib.util
    import json

    from src.jobs.manager import JobManager

    scheduler_path = Path("/data1024/macromnex/runtime/gpu/with_gpu.py")
    spec = importlib.util.spec_from_file_location("coda_with_gpu_async", scheduler_path)
    scheduler = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = scheduler
    spec.loader.exec_module(scheduler)

    script = tmp_path / "record_env.py"
    output = tmp_path / "env.json"
    script.write_text(
        "import json, os\n"
        "from pathlib import Path\n"
        f"Path({str(output)!r}).write_text(json.dumps({{"
        "'scheduler': os.environ.get('CODA_GPU_SCHEDULER_ACTIVE'), "
        "'cuda': os.environ.get('CUDA_VISIBLE_DEVICES')}))\n"
    )
    manager = JobManager(tmp_path / "jobs", interpreter=str(MAIN_PYTHON))
    command = manager._build_command(
        script_path=str(script),
        args={},
        gpu=True,
        interpreter=str(MAIN_PYTHON),
    )
    parsed = scheduler.build_parser().parse_args(command[2:])

    assert parsed.command[0] == "--"
    assert parsed.command[1] == str(MAIN_PYTHON)
    assert parsed.command[2] == str(script)

    scheduler_status = scheduler.GpuScheduler().run(
        project="coda_mcp",
        priority="P0",
        min_vram_gb=1,
        device=0,
        command=parsed.command[1:],
        timeout_seconds=30,
        queue_timeout_seconds=30,
    )
    assert scheduler_status.returncode == 0
    payload = json.loads(output.read_text())
    assert payload["cuda"] == "0"

    environment = manager._job_environment(gpu=True)
    assert environment["CODA_GPU_SCHEDULER_ACTIVE"] == "1"


def test_job_result_rejects_malformed_csv_artifact(tmp_path):
    from src.jobs.manager import JobManager

    script = tmp_path / "bad_artifact.py"
    artifact = tmp_path / "bad.csv"
    script.write_text(
        "from pathlib import Path\n"
        f"Path({str(artifact)!r}).write_text('wrong,header\\n1,2\\n')\n"
    )
    manager = JobManager(tmp_path / "jobs")
    submitted = manager.submit_job(
        str(script),
        {},
        expected_outputs=[str(artifact)],
        interpreter=str(MAIN_PYTHON),
    )
    for _ in range(100):
        status = manager.get_job_status(submitted["job_id"])
        if status.get("status") in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)

    result = manager.get_job_result(submitted["job_id"])
    assert result["status"] == "error"
    assert "artifact" in result["error"].lower()


def test_job_result_surfaces_training_mode(tmp_path):
    from src.jobs.manager import JobManager

    script = tmp_path / "write_result.py"
    artifact = tmp_path / "result.json"
    script.write_text(
        "import json\n"
        "from pathlib import Path\n"
        f"Path({str(artifact)!r}).write_text(json.dumps("
        "{'status':'success','training_mode':'mock','artifact_kind':'mock'}))\n"
    )
    manager = JobManager(tmp_path / "jobs")
    submitted = manager.submit_job(
        str(script),
        {},
        expected_outputs=[str(artifact)],
        interpreter=str(MAIN_PYTHON),
    )
    for _ in range(100):
        status = manager.get_job_status(submitted["job_id"])
        if status.get("status") in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)

    result = manager.get_job_result(submitted["job_id"])
    assert result["status"] == "success"
    assert result["training_mode"] == "mock"
    assert result["artifact_kind"] == "mock"


def test_job_manager_default_interpreter_is_audited_runtime(monkeypatch):
    from src.jobs.manager import JobManager

    monkeypatch.delenv("CODA_SCRIPT_PYTHON", raising=False)
    manager = JobManager()
    assert (
        "/data1024/macromnex/runtime/coda_mcp/env_py3.7/" in manager.interpreter
    )
    assert Path(manager.interpreter).name.startswith("python")


def test_sync_gpu_runner_marks_scheduler_context(monkeypatch, tmp_path):
    import src.server as server

    captured = {}

    class FakeProcess:
        returncode = 0

        def communicate(self, timeout=None):
            return '{"status": "success"}', ""

    def fake_popen(command, **kwargs):
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return FakeProcess()

    monkeypatch.setattr(server.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(server.job_manager, "_build_command", lambda **kwargs: ["scheduler"])
    monkeypatch.delenv("CODA_GPU_SCHEDULER_ACTIVE", raising=False)

    result = server._run_script(
        "coda_model_inference.py",
        {},
        gpu=True,
        timeout=10,
    )

    assert result["status"] == "success"
    assert captured["env"]["CODA_GPU_SCHEDULER_ACTIVE"] == "1"


def test_validation_rejects_empty_sequence():
    from scripts.lib.boda_utils import validate_sequences

    result = validate_sequences(["ACGT", "", "N" * 20])

    assert result["status"] == "success"
    assert result["valid_sequences"] == 2
    assert len(result["invalid_sequences"]) == 1
    assert result["invalid_sequences"][0]["issue"] == "Empty sequence"


def test_sequence_validation_treats_n_as_valid_degenerate_base():
    from scripts.lib.boda_utils import validate_sequences

    result = validate_sequences(["ATCGNNNATCG", "acgtn" * 10])

    assert result["status"] == "success"
    assert result["valid_sequences"] == 2
    assert result["invalid_sequences"] == []

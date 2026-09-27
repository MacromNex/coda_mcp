"""MCP Server for CODA DNA Activity Prediction Tools

Provides both synchronous and asynchronous (submit) APIs for CODA tools:
- DNA sequence activity prediction
- DNA sequence generation and optimization
- MPRA model training

Fast operations use sync API, long-running operations use submit API with job tracking.
"""

import sys
from pathlib import Path
from typing import Optional, List, Union
from loguru import logger

# Setup paths
SCRIPT_DIR = Path(__file__).parent.resolve()
MCP_ROOT = SCRIPT_DIR.parent
SCRIPTS_DIR = MCP_ROOT / "scripts"
sys.path.insert(0, str(MCP_ROOT)) # Add project root to path
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

from fastmcp import FastMCP

from jobs.manager import job_manager

# Create MCP server
mcp = FastMCP("coda")

# ==============================================================================
# Job Management Tools (for async operations)
# ==============================================================================

@mcp.tool()
def get_job_status(job_id: str) -> dict:
    """
    Get the status of a submitted job.

    Args:
        job_id: The job ID returned from a submit_* function

    Returns:
        Dictionary with job status, timestamps, and any errors
    """
    return job_manager.get_job_status(job_id)

@mcp.tool()
def get_job_result(job_id: str) -> dict:
    """
    Get the results of a completed job.

    Args:
        job_id: The job ID of a completed job

    Returns:
        Dictionary with the job results or error if not completed
    """
    return job_manager.get_job_result(job_id)

@mcp.tool()
def get_job_log(job_id: str, tail: int = 50) -> dict:
    """
    Get log output from a running or completed job.

    Args:
        job_id: The job ID to get logs for
        tail: Number of lines from end (default: 50, use 0 for all)

    Returns:
        Dictionary with log lines and total line count
    """
    return job_manager.get_job_log(job_id, tail)

@mcp.tool()
def cancel_job(job_id: str) -> dict:
    """
    Cancel a running job.

    Args:
        job_id: The job ID to cancel

    Returns:
        Success or error message
    """
    return job_manager.cancel_job(job_id)

@mcp.tool()
def list_jobs(status: Optional[str] = None) -> dict:
    """
    List all submitted jobs.

    Args:
        status: Filter by status (pending, running, completed, failed, cancelled)

    Returns:
        List of jobs with their status
    """
    return job_manager.list_jobs(status)

# ==============================================================================
# Synchronous Tools (for fast operations < 10 min)
# ==============================================================================

@mcp.tool()
def predict_dna_activity(
    sequences: Union[str, List[str]],
    model_path: Optional[str] = None,
    input_file: Optional[str] = None,
    output_file: Optional[str] = None,
    batch_size: int = 128,
    use_reverse_complement: bool = True,
    validate_only: bool = False
) -> dict:
    """
    Predict DNA sequence activity using CODA models (fast operation).

    Fast operation suitable for small sets of sequences (~2-5 seconds).
    For large-scale prediction, use submit_dna_activity_prediction.

    Args:
        sequences: Single sequence string or list of DNA sequences
        model_path: Path to pre-trained CODA model (.tar.gz or .pt)
        input_file: Input file with DNA sequences (alternative to sequences)
        output_file: Optional path to save predictions CSV
        batch_size: Batch size for inference
        use_reverse_complement: Whether to use reverse complement averaging
        validate_only: Only validate sequences without running inference

    Returns:
        Dictionary with predictions for K562, HepG2, SKNSH cell types

    Example:
        predict_dna_activity(sequences=["ATCGATCGATCG"], model_path="model.tar.gz")
    """
    try:
        # Import here to avoid loading issues
        from scripts.coda_model_inference import run_coda_inference

        # Convert single sequence to list
        if isinstance(sequences, str):
            sequences = [sequences]

        # Create temporary input if sequences provided directly
        temp_input = None
        if sequences and not input_file:
            import tempfile
            temp_input = tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False)
            for seq in sequences:
                temp_input.write(f"{seq}\\n")
            temp_input.close()
            input_file = temp_input.name

        result = run_coda_inference(
            model_path=model_path,
            input_file=input_file,
            output_file=output_file,
            batch_size=batch_size,
            use_reverse_complement=use_reverse_complement,
            validate_only=validate_only
        )

        # Clean up temp file
        if temp_input:
            import os
            os.unlink(temp_input.name)

        return {"status": "success", **result}

    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except Exception as e:
        logger.error(f"predict_dna_activity failed: {e}")
        return {"status": "error", "error": str(e)}

@mcp.tool()
def generate_dna_sequences(
    algorithm: str = "MockGeneration",
    length: int = 200,
    n_proposals: int = 10,
    target_feature: int = 0,
    model_path: Optional[str] = None,
    output_file: Optional[str] = None,
    energy_threshold: float = -0.5
) -> dict:
    """
    Generate optimized DNA sequences using CODA (fast operation for small batches).

    Fast operation suitable for small numbers of sequences (~1-5 seconds).
    For large-scale generation, use submit_dna_sequence_generation.

    Args:
        algorithm: Generation algorithm ("MockGeneration", "FastSeqProp", "SimulatedAnnealing")
        length: Target sequence length
        n_proposals: Number of sequences to generate
        target_feature: Target cell type (0=K562, 1=HepG2, 2=SKNSH)
        model_path: Path to pre-trained CODA model (required for non-mock algorithms)
        output_file: Optional path to save generated sequences CSV
        energy_threshold: Energy threshold for filtering sequences

    Returns:
        Dictionary with generated sequences and energy scores

    Example:
        generate_dna_sequences(algorithm="MockGeneration", length=100, n_proposals=5)
    """
    try:
        import subprocess
        import json
        
        script_path = str(SCRIPTS_DIR / "coda_sequence_generation.py")
        command = [
            sys.executable,  # Use the same python interpreter
            script_path,
            "--algorithm", algorithm,
            "--length", str(length),
            "--n-proposals", str(n_proposals),
            "--target-feature", str(target_feature),
            "--energy-threshold", str(energy_threshold)
        ]
        
        if model_path:
            command.extend(["--model-path", model_path])
        if output_file:
            command.extend(["--output", output_file])
            
        process = subprocess.run(command, capture_output=True, text=True, check=False)
        
        if process.returncode != 0:
            logger.error(f"Error running coda_sequence_generation.py: {process.stderr}")
            return {"status": "error", "error": f"Generation script failed: {process.stderr}"}
            
        try:
            result = json.loads(process.stdout)
            return result
        except json.JSONDecodeError:
            logger.error(f"Failed to parse JSON output from coda_sequence_generation.py: {process.stdout}")
            return {"status": "error", "error": f"Invalid output from script: {process.stdout}"}

    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except Exception as e:
        logger.error(f"generate_dna_sequences failed: {e}")
        return {"status": "error", "error": str(e)}

# ==============================================================================
# Submit Tools (for long-running operations > 10 min)
# ==============================================================================

@mcp.tool()
def submit_dna_activity_prediction(
    input_file: str,
    model_path: str,
    output_dir: Optional[str] = None,
    batch_size: int = 128,
    use_reverse_complement: bool = True,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit DNA activity prediction for background processing.

    This operation may take more than 10 minutes for large sequence files.
    Use get_job_status() to monitor progress and get_job_result() to retrieve results.

    Args:
        input_file: Input file with DNA sequences
        model_path: Path to pre-trained CODA model (.tar.gz or .pt)
        output_dir: Directory to save outputs
        batch_size: Batch size for inference
        use_reverse_complement: Whether to use reverse complement averaging
        job_name: Optional name for the job (for easier tracking)

    Returns:
        Dictionary with job_id for tracking. Use:
        - get_job_status(job_id) to check progress
        - get_job_result(job_id) to get results when completed
        - get_job_log(job_id) to see execution logs

    Example:
        submit_dna_activity_prediction("large_sequences.txt", "model.tar.gz", "results/")
    """
    script_path = str(SCRIPTS_DIR / "coda_model_inference.py")

    # Set up output
    if output_dir:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        output_file = output_path / "predictions.csv"
    else:
        output_file = None

    return job_manager.submit_job(
        script_path=script_path,
        args={
            "model-path": model_path,
            "input": input_file,
            "output": str(output_file) if output_file else None,
            "batch-size": batch_size,
            "no-reverse-complement": not use_reverse_complement
        },
        job_name=job_name or f"dna_prediction_{Path(input_file).stem}"
    )

@mcp.tool()
def submit_dna_sequence_generation(
    algorithm: str,
    length: int = 200,
    n_proposals: int = 100,
    target_feature: int = 0,
    model_path: Optional[str] = None,
    output_dir: Optional[str] = None,
    energy_threshold: float = -0.5,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit DNA sequence generation for background processing.

    This operation may take more than 10 minutes for large numbers of sequences.
    Use get_job_status() to monitor progress and get_job_result() to retrieve results.

    Args:
        algorithm: Generation algorithm ("MockGeneration", "FastSeqProp", "SimulatedAnnealing")
        length: Target sequence length
        n_proposals: Number of sequences to generate
        target_feature: Target cell type (0=K562, 1=HepG2, 2=SKNSH)
        model_path: Path to pre-trained CODA model (required for non-mock algorithms)
        output_dir: Directory to save outputs
        energy_threshold: Energy threshold for filtering sequences
        job_name: Optional name for the job

    Returns:
        Dictionary with job_id for tracking the generation job

    Example:
        submit_dna_sequence_generation("FastSeqProp", length=300, n_proposals=1000)
    """
    script_path = str(SCRIPTS_DIR / "coda_sequence_generation.py")

    # Set up output
    if output_dir:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        output_file = output_path / "generated_sequences.csv"
    else:
        output_file = None

    return job_manager.submit_job(
        script_path=script_path,
        args={
            "algorithm": algorithm,
            "target-feature": target_feature,
            "length": length,
            "n-proposals": n_proposals,
            "model-path": model_path,
            "output": str(output_file) if output_file else None,
            "energy-threshold": energy_threshold
        },
        job_name=job_name or f"dna_generation_{algorithm}_{n_proposals}"
    )

@mcp.tool()
def submit_coda_model_training(
    data_file: str,
    output_dir: str,
    training_mode: str = "real",
    max_epochs: int = 5,
    batch_size: int = 64,
    lr: float = 0.001,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit CODA model training for background processing.

    This operation typically takes 10-60+ minutes depending on data size and epochs.
    Use get_job_status() to monitor progress and get_job_result() to retrieve results.

    Args:
        data_file: Path to MPRA training dataset (TSV format)
        output_dir: Output directory for trained model and results
        training_mode: Training mode ("real" or "mock")
        max_epochs: Maximum training epochs
        batch_size: Training batch size
        lr: Learning rate
        job_name: Optional name for the job

    Returns:
        Dictionary with job_id for tracking the training job

    Example:
        submit_coda_model_training("train.tsv", "models/", max_epochs=10)
    """
    script_path = str(SCRIPTS_DIR / "coda_model_training.py")

    # Ensure output directory exists
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    return job_manager.submit_job(
        script_path=script_path,
        args={
            "data-file": data_file,
            "output-dir": output_dir,
            "training-mode": training_mode,
            "max-epochs": max_epochs,
            "batch-size": batch_size,
            "lr": lr
        },
        job_name=job_name or f"coda_training_{Path(data_file).stem}"
    )

# ==============================================================================
# Batch Processing Tools
# ==============================================================================

@mcp.tool()
def submit_batch_dna_prediction(
    input_files: List[str],
    model_path: str,
    output_dir: Optional[str] = None,
    batch_size: int = 128,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit batch DNA activity prediction for multiple input files.

    Processes multiple sequence files in a single job. Suitable for:
    - Processing many sequence files at once
    - Large-scale DNA activity prediction
    - Parallel processing of independent sequence files

    Args:
        input_files: List of input file paths with DNA sequences
        model_path: Path to pre-trained CODA model
        output_dir: Directory to save all outputs
        batch_size: Batch size for all predictions
        job_name: Optional name for the batch job

    Returns:
        Dictionary with job_id for tracking the batch job

    Example:
        submit_batch_dna_prediction(["seq1.txt", "seq2.txt"], "model.tar.gz", "results/")
    """
    if not output_dir:
        output_dir = f"batch_prediction_{len(input_files)}_files"

    # Create a custom batch script job
    job_id = job_manager.submit_job(
        script_path="batch_prediction",  # Special identifier
        args={
            "input_files": input_files,
            "model_path": model_path,
            "output_dir": output_dir,
            "batch_size": batch_size
        },
        job_name=job_name or f"batch_prediction_{len(input_files)}_files"
    )

    # We'll handle this as multiple individual jobs for now
    # In a production system, you'd implement proper batch handling
    return job_id

# ==============================================================================
# Validation and Utility Tools
# ==============================================================================

@mcp.tool()
def validate_dna_sequences(sequences: Union[str, List[str]]) -> dict:
    """
    Validate DNA sequences for CODA compatibility.

    Args:
        sequences: Single sequence string or list of DNA sequences

    Returns:
        Dictionary with validation results for each sequence
    """
    try:
        from scripts.lib.boda_utils import validate_sequences

        if isinstance(sequences, str):
            sequences = [sequences]

        valid_sequences, invalid_sequences = validate_sequences(sequences)

        return {
            "status": "success",
            "total_sequences": len(sequences),
            "valid_sequences": len(valid_sequences),
            "invalid_sequences": len(invalid_sequences),
            "validation_details": {
                "valid": valid_sequences,
                "invalid": invalid_sequences
            }
        }

    except Exception as e:
        logger.error(f"validate_dna_sequences failed: {e}")
        return {"status": "error", "error": str(e)}

@mcp.tool()
def get_coda_info() -> dict:
    """
    Get information about CODA models and capabilities.

    Returns:
        Dictionary with CODA model information and usage examples
    """
    return {
        "status": "success",
        "coda_info": {
            "description": "CODA (Computational Optimization of DNA Activity) predicts and optimizes DNA sequence activity",
            "capabilities": [
                "DNA sequence activity prediction for K562, HepG2, SKNSH cell types",
                "DNA sequence generation and optimization",
                "MPRA (Massively Parallel Reporter Assay) model training"
            ],
            "cell_types": {
                "0": "K562 (chronic myelogenous leukemia)",
                "1": "HepG2 (hepatocellular carcinoma)",
                "2": "SKNSH (neuroblastoma)"
            },
            "algorithms": {
                "MockGeneration": "Mock generation for testing (no model required)",
                "FastSeqProp": "Fast sequence proposal algorithm (requires model)",
                "SimulatedAnnealing": "Simulated annealing optimization (requires model)"
            },
            "sync_tools": {
                "predict_dna_activity": "Fast DNA activity prediction (<10 sequences)",
                "generate_dna_sequences": "Fast DNA generation (<100 sequences)",
                "validate_dna_sequences": "Sequence validation and checking"
            },
            "submit_tools": {
                "submit_dna_activity_prediction": "Large-scale DNA prediction",
                "submit_dna_sequence_generation": "Large-scale DNA generation",
                "submit_coda_model_training": "Model training on MPRA data"
            },
            "example_workflows": {
                "quick_prediction": "Use predict_dna_activity with sequences=[\"ATCGATCG\"]",
                "large_prediction": "Use submit_dna_activity_prediction with input file",
                "sequence_design": "Use generate_dna_sequences with target cell type",
                "model_training": "Use submit_coda_model_training with MPRA dataset"
            }
        }
    }

# ==============================================================================
# Entry Point
# ==============================================================================

if __name__ == "__main__":
    mcp.run()
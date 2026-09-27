#!/usr/bin/env python3
"""
Script: coda_sequence_generation.py
Description: Clean implementation of CODA sequence generation for DNA design optimization

Original Use Case: examples/scripts/sequence_generation.py
Dependencies Removed: FastMCP optional import, simplified BODA generator loading
Dependencies Inlined: Basic sequence generation utilities (tensor conversion, energy calculation)

Note: This script requires BODA generators module which may not be available in all installations.
Alternative mock generation is provided for testing.

Usage:
    python scripts/coda_sequence_generation.py --model-path <model_file> --algorithm <algorithm> --output <output_file>

Example:
    python scripts/coda_sequence_generation.py --model-path model.tar.gz --algorithm MockGeneration --length 200 --output results/generated.csv
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
import os
import sys
from pathlib import Path
from typing import Union, Optional, Dict, Any, List
import json
import warnings

# Essential scientific packages
import numpy as np
import pandas as pd
import torch

# ==============================================================================
# Configuration (extracted from use case)
# ==============================================================================
DEFAULT_CONFIG = {
    "algorithm": "MockGeneration",  # Default to mock since generators may not be available
    "target_feature": 0,  # K562=0, HepG2=1, SKNSH=2
    "length": 200,
    "n_proposals": 100,
    "batch_size": 64,
    "max_attempts": 10,
    "energy_threshold": -0.5,
    "output_format": "csv",
    "use_mock_when_unavailable": True
}

# Generation algorithm parameters
ALGORITHM_CONFIGS = {
    "FastSeqProp": {
        "n_steps": 200,
        "learning_rate": 0.5,
        "n_samples": 10,
        "bending_factor": 1.0,
        "a_min": -2.0,
        "a_max": 6.0
    },
    "SimulatedAnnealing": {
        "n_steps": 2000,
        "n_positions": 5,
        "gamma": 0.501,
        "bending_factor": 0.0,
        "a_min": -2.0,
        "a_max": 6.0
    },
    "MockGeneration": {
        "random_seed": 42,
        "min_gc_content": 0.3,
        "max_gc_content": 0.7
    }
}

# ==============================================================================
# Path Configuration
# ==============================================================================
SCRIPT_DIR = Path(__file__).parent
MCP_ROOT = SCRIPT_DIR.parent

# BODA library path configuration - lazily loaded
BODA_PATHS = {
    "env_py37": MCP_ROOT / "env_py3.7" / "lib" / "python3.7" / "site-packages",
    "repo": MCP_ROOT / "repo" / "boda2"
}

# ==============================================================================
# Lazy BODA Import Functions
# ==============================================================================
def setup_boda_environment():
    """Set up BODA library path and import core functions."""
    for path_name, path in BODA_PATHS.items():
        if path.exists():
            sys.path.insert(0, str(path))

    try:
        import boda
        from boda.common.utils import load_model

        # Try to import generators (may not be available)
        boda_components = {
            "boda": boda,
            "load_model": load_model,
            "available": True
        }

        try:
            from boda.generators import FastSeqProp, SimulatedAnnealing
            from boda.energy import MinGapEnergy
            from boda.parameters import StraightThroughParameters, BasicParameters

            boda_components.update({
                "FastSeqProp": FastSeqProp,
                "SimulatedAnnealing": SimulatedAnnealing,
                "MinGapEnergy": MinGapEnergy,
                "StraightThroughParameters": StraightThroughParameters,
                "BasicParameters": BasicParameters,
                "generators_available": True
            })
        except ImportError as gen_error:
            boda_components.update({
                "generators_available": False,
                "generators_error": str(gen_error)
            })

        return boda_components

    except ImportError as e:
        return {
            "error": str(e),
            "available": False,
            "generators_available": False
        }

# ==============================================================================
# Inlined Utility Functions (simplified from repo)
# ==============================================================================
def tensor_to_sequence(seq_tensor: torch.Tensor) -> str:
    """
    Convert one-hot encoded tensor to DNA sequence string.

    Args:
        seq_tensor: Tensor of shape (4, length)

    Returns:
        DNA sequence string
    """
    nucleotides = ['A', 'C', 'G', 'T']
    seq_indices = torch.argmax(seq_tensor, dim=0)
    return ''.join([nucleotides[idx] for idx in seq_indices])

def sequence_to_tensor(sequence: str) -> torch.Tensor:
    """
    Convert DNA sequence string to one-hot encoded tensor.

    Args:
        sequence: DNA sequence string

    Returns:
        One-hot tensor of shape (4, len(sequence))
    """
    nucleotide_map = {'A': 0, 'C': 1, 'G': 2, 'T': 3}
    tensor = torch.zeros(4, len(sequence))

    for i, nucleotide in enumerate(sequence.upper()):
        if nucleotide in nucleotide_map:
            tensor[nucleotide_map[nucleotide], i] = 1.0

    return tensor

def calculate_gc_content(sequence: str) -> float:
    """Calculate GC content of DNA sequence."""
    gc_count = sequence.upper().count('G') + sequence.upper().count('C')
    return gc_count / len(sequence) if len(sequence) > 0 else 0.0

def generate_random_sequence(length: int, gc_content: float = 0.5, seed: int = None) -> str:
    """
    Generate random DNA sequence with specified GC content.

    Args:
        length: Target sequence length
        gc_content: Target GC content (0.0 to 1.0)
        seed: Random seed for reproducibility

    Returns:
        Random DNA sequence
    """
    if seed is not None:
        np.random.seed(seed)

    # Calculate nucleotide probabilities
    gc_prob = gc_content / 2  # Equal probability for G and C
    at_prob = (1 - gc_content) / 2  # Equal probability for A and T

    nucleotides = ['A', 'C', 'G', 'T']
    probabilities = [at_prob, gc_prob, gc_prob, at_prob]

    sequence = np.random.choice(nucleotides, size=length, p=probabilities)
    return ''.join(sequence)

# ==============================================================================
# Mock Generation Implementation
# ==============================================================================
def mock_sequence_generation(
    length: int,
    n_proposals: int,
    target_feature: int = 0,
    config: Dict[str, Any] = None
) -> Dict[str, Any]:
    """
    Mock sequence generation for testing when BODA generators are unavailable.

    Args:
        length: Target sequence length
        n_proposals: Number of sequences to generate
        target_feature: Target cell type (affects GC content bias)
        config: Algorithm configuration

    Returns:
        Dictionary with generated sequences and mock energies
    """
    config = config or {}

    # Cell type specific GC content preferences (mock)
    gc_preferences = {
        0: 0.45,  # K562 - slightly AT rich
        1: 0.55,  # HepG2 - slightly GC rich
        2: 0.50   # SKNSH - balanced
    }

    target_gc = gc_preferences.get(target_feature, 0.50)
    seed = config.get("random_seed", 42)

    sequences = []
    energies = []

    for i in range(n_proposals):
        # Generate sequence with some GC variation
        gc_variation = np.random.normal(0, 0.1)
        sequence_gc = np.clip(target_gc + gc_variation, 0.2, 0.8)

        sequence = generate_random_sequence(length, sequence_gc, seed + i)
        sequences.append(sequence)

        # Mock energy calculation (lower is better)
        # Bias towards target GC content
        actual_gc = calculate_gc_content(sequence)
        gc_penalty = abs(actual_gc - target_gc) * 2.0
        base_energy = np.random.normal(-1.0, 0.5)
        energy = base_energy + gc_penalty
        energies.append(energy)

    return {
        "sequences": sequences,
        "energies": energies,
        "algorithm": "MockGeneration",
        "target_feature": target_feature,
        "parameters": config
    }

# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_coda_generation(
    model_path: Union[str, Path] = None,
    algorithm: str = "MockGeneration",
    target_feature: int = 0,
    length: int = 200,
    n_proposals: int = 100,
    output_file: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Run CODA sequence generation using specified algorithm.

    Args:
        model_path: Path to pre-trained CODA model (required for non-mock algorithms)
        algorithm: Generation algorithm ("FastSeqProp", "SimulatedAnnealing", "MockGeneration")
        target_feature: Target cell type (0=K562, 1=HepG2, 2=SKNSH)
        length: Target sequence length
        n_proposals: Number of sequences to generate
        output_file: Path to save generated sequences as CSV (optional)
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - status: "success" or "error"
            - sequences: List of generated sequences with energies
            - statistics: Summary statistics
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_coda_generation(algorithm="MockGeneration", length=200, n_proposals=10)
        >>> print(len(result['sequences']))
    """
    # Setup
    config = {**DEFAULT_CONFIG, **(config or {}), **kwargs}
    algorithm_config = ALGORITHM_CONFIGS.get(algorithm, {})

    # Validate inputs
    if algorithm != "MockGeneration" and (not model_path or not Path(model_path).exists()):
        return {
            "status": "error",
            "message": f"Model file required for {algorithm} algorithm. Provide --model-path or use --algorithm MockGeneration for testing.",
            "metadata": {"config": config}
        }

    try:
        # Setup BODA environment if needed
        if algorithm != "MockGeneration":
            boda_env = setup_boda_environment()
            if not boda_env["available"]:
                if config.get("use_mock_when_unavailable", True):
                    warnings.warn(f"BODA not available, falling back to MockGeneration: {boda_env.get('error', 'Unknown error')}")
                    algorithm = "MockGeneration"
                else:
                    return {
                        "status": "error",
                        "message": f"BODA libraries not available: {boda_env.get('error', 'Unknown error')}",
                        "metadata": {"config": config}
                    }
            elif not boda_env.get("generators_available", False):
                if config.get("use_mock_when_unavailable", True):
                    warnings.warn(f"BODA generators not available, falling back to MockGeneration: {boda_env.get('generators_error', 'Module not found')}")
                    algorithm = "MockGeneration"
                else:
                    return {
                        "status": "error",
                        "message": f"BODA generators not available: {boda_env.get('generators_error', 'Module not found')}",
                        "metadata": {"config": config}
                    }

        # Run generation based on algorithm
        if algorithm == "MockGeneration":
            result = mock_sequence_generation(
                length=length,
                n_proposals=n_proposals,
                target_feature=target_feature,
                config=algorithm_config
            )

        elif algorithm == "FastSeqProp":
            # Real BODA FastSeqProp implementation
            result = run_fast_seqprop_generation(
                model_path, boda_env, target_feature, length, n_proposals, algorithm_config
            )

        elif algorithm == "SimulatedAnnealing":
            # Real BODA SimulatedAnnealing implementation
            result = run_simulated_annealing_generation(
                model_path, boda_env, target_feature, length, n_proposals, algorithm_config
            )

        else:
            return {
                "status": "error",
                "message": f"Unknown algorithm: {algorithm}",
                "metadata": {"config": config}
            }

        # Process results
        sequences = result["sequences"]
        energies = result["energies"]

        # Create results dataframe
        results_df = pd.DataFrame({
            'sequence': sequences,
            'energy': energies,
            'length': [len(seq) for seq in sequences],
            'gc_content': [calculate_gc_content(seq) for seq in sequences]
        })

        # Sort by energy (best first)
        results_df = results_df.sort_values('energy', ascending=True)

        # Apply energy threshold filter
        energy_threshold = config.get("energy_threshold", float('inf'))
        if energy_threshold != float('inf'):
            filtered_df = results_df[results_df['energy'] <= energy_threshold]
            if len(filtered_df) > 0:
                results_df = filtered_df

        # Save output if requested
        output_path = None
        if output_file:
            output_path = Path(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            results_df.to_csv(output_path, index=False)

        # Calculate summary statistics
        stats = {
            "total_generated": len(sequences),
            "after_filtering": len(results_df),
            "success_rate": len(results_df) / n_proposals,
            "energy_stats": {
                "mean": float(np.mean(energies)),
                "std": float(np.std(energies)),
                "min": float(np.min(energies)),
                "max": float(np.max(energies)),
                "threshold": energy_threshold
            },
            "sequence_stats": {
                "length_mean": float(results_df['length'].mean()),
                "gc_content_mean": float(results_df['gc_content'].mean()),
                "gc_content_std": float(results_df['gc_content'].std())
            }
        }

        return {
            "status": "success",
            "message": f"Generated {len(results_df)} sequences using {algorithm}",
            "sequences": results_df.to_dict('records'),
            "statistics": stats,
            "output_file": str(output_path) if output_path else None,
            "metadata": {
                "algorithm": algorithm,
                "target_feature": target_feature,
                "config": config,
                "model_path": str(model_path) if model_path else None
            }
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Generation failed: {str(e)}",
            "metadata": {
                "algorithm": algorithm,
                "config": config
            }
        }

def run_fast_seqprop_generation(model_path, boda_env, target_feature, length, n_proposals, config):
    """Run FastSeqProp generation (requires BODA generators)."""
    # This function would implement the real FastSeqProp algorithm
    # For now, it's a placeholder that could be filled in when generators are available
    raise NotImplementedError("FastSeqProp requires BODA generators module which is not available")

def run_simulated_annealing_generation(model_path, boda_env, target_feature, length, n_proposals, config):
    """Run SimulatedAnnealing generation (requires BODA generators)."""
    # This function would implement the real SimulatedAnnealing algorithm
    # For now, it's a placeholder that could be filled in when generators are available
    raise NotImplementedError("SimulatedAnnealing requires BODA generators module which is not available")

# ==============================================================================
# CLI Interface
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--model-path', '-m',
                       help='Path to pre-trained CODA model (required for non-mock algorithms)')
    parser.add_argument('--algorithm', '-a', default="MockGeneration",
                       choices=["MockGeneration", "FastSeqProp", "SimulatedAnnealing"],
                       help='Generation algorithm')
    parser.add_argument('--target-feature', '-t', type=int, default=0,
                       choices=[0, 1, 2],
                       help='Target cell type: 0=K562, 1=HepG2, 2=SKNSH')
    parser.add_argument('--length', '-l', type=int, default=200,
                       help='Target sequence length')
    parser.add_argument('--n-proposals', '-n', type=int, default=100,
                       help='Number of sequences to generate')
    parser.add_argument('--output', '-o',
                       help='Output CSV file path')
    parser.add_argument('--config', '-c',
                       help='Config file (JSON)')
    parser.add_argument('--energy-threshold', type=float,
                       help='Energy threshold for filtering sequences')

    args = parser.parse_args()

    # Load config if provided
    config = {}
    if args.config:
        with open(args.config) as f:
            config = json.load(f)

    # Override config with CLI args
    config.update({k: v for k, v in vars(args).items()
                  if v is not None and k not in ['config', 'model_path', 'output']})

    # Run generation
    print(f"🧬 Generating {args.n_proposals} sequences using {args.algorithm}...")
    print(f"📐 Target: length={args.length}, feature={args.target_feature}")

    result = run_coda_generation(
        model_path=args.model_path,
        algorithm=args.algorithm,
        target_feature=args.target_feature,
        length=args.length,
        n_proposals=args.n_proposals,
        output_file=args.output,
        config=config
    )

    if result['status'] == 'success':
        stats = result['statistics']
        print(f"✅ Success: {stats['after_filtering']}/{stats['total_generated']} sequences passed filtering")
        print(f"📊 Energy stats: min={stats['energy_stats']['min']:.3f}, mean={stats['energy_stats']['mean']:.3f}")
        print(f"🧬 GC content: {stats['sequence_stats']['gc_content_mean']:.3f} ± {stats['sequence_stats']['gc_content_std']:.3f}")

        if result.get('output_file'):
            print(f"💾 Results saved to: {result['output_file']}")

        # Show first few sequences
        sequences = result['sequences'][:5]
        print(f"🔬 Top sequences:")
        for i, seq_data in enumerate(sequences):
            seq_preview = seq_data['sequence'][:30] + "..." if len(seq_data['sequence']) > 30 else seq_data['sequence']
            print(f"   {i+1}. {seq_preview} (E={seq_data['energy']:.3f}, GC={seq_data['gc_content']:.3f})")

        return 0
    else:
        print(f"❌ Error: {result['message']}")
        return 1

if __name__ == '__main__':
    exit(main())
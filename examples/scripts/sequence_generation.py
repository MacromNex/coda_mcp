#!/usr/bin/env python3
"""
CODA Sequence Generation Script
Converts sequence design workflows from run_generators.ipynb to standalone script.
"""

import os
import sys
import argparse
import torch
import numpy as np
import pandas as pd
from typing import List, Dict, Optional

# Add the CODA library to the path
sys.path.append(os.path.join(os.path.dirname(__file__), '../../env_py3.7/lib/python3.7/site-packages'))
sys.path.append(os.path.join(os.path.dirname(__file__), '../../repo/boda2'))

try:
    import boda
    from boda.common.utils import load_model
    from boda.generators import FastSeqProp, SimulatedAnnealing, AdaLead, ZeroOrderMarkov
    from boda.energy import MinGapEnergy
    from boda.parameters import StraightThroughParameters, BasicParameters, PassThroughParameters
except ImportError as e:
    print(f"Warning: BODA libraries not available: {e}")
    print("This script requires the CODA environment to be properly installed.")

# Try to import FastMCP for MCP server functionality (optional)
try:
    from fastmcp import FastMCP
    mcp = FastMCP("CODA Sequence Generation")
    HAS_FASTMCP = True
except ImportError:
    HAS_FASTMCP = False
    # Create a dummy decorator for standalone mode
    def mcp_tool():
        def decorator(func):
            return func
        return decorator

    class DummyMCP:
        def tool(self):
            return mcp_tool()
        def run(self):
            pass

    mcp = DummyMCP()

@mcp.tool()
def generate_sequences_fast_seqprop(
    model_path: str,
    target_feature: int = 0,
    length: int = 200,
    n_samples: int = 10,
    n_proposals: int = 1000,
    n_steps: int = 200,
    learning_rate: float = 0.5,
    batch_size: int = 256,
    a_min: float = -2.0,
    a_max: float = 6.0,
    bending_factor: float = 1.0,
    energy_threshold: float = -0.5,
    max_attempts: int = 40,
    output_file: str = None
) -> dict:
    """
    Generate DNA sequences using Fast SeqProp optimization algorithm.

    Args:
        model_path: Path to pre-trained oracle model
        target_feature: Index of target cell type/feature (0=K562, 1=HepG2, 2=SKNSH for Malinois)
        length: Target sequence length
        n_samples: Number of samples per proposal distribution
        n_proposals: Number of proposal distributions to generate
        n_steps: Number of optimization steps
        learning_rate: Learning rate for optimization
        batch_size: Batch size for optimization
        a_min: Minimum energy threshold
        a_max: Maximum energy threshold
        bending_factor: Energy function bending factor
        energy_threshold: Threshold for accepting sequences
        max_attempts: Maximum optimization attempts
        output_file: Optional path to save generated sequences

    Returns:
        Dictionary with generated sequences and statistics
    """
    try:
        # Load oracle model
        model_info = load_model(model_path)
        model = model_info["model"]
        model.eval()

        # Initialize parameters
        params = StraightThroughParameters(
            batch_size=batch_size,
            n_channels=4,
            length=length,
            n_samples=n_samples,
            use_norm=True,
            use_affine=False
        )

        # Initialize energy function
        energy = MinGapEnergy(
            model=model,
            target_feature=target_feature,
            bending_factor=bending_factor,
            a_min=a_min,
            a_max=a_max
        )

        # Initialize generator
        generator = FastSeqProp(
            parameters=params,
            energy=energy,
            n_steps=n_steps,
            learning_rate=learning_rate
        )

        # Generate sequences
        generated_sequences = []
        generated_energies = []
        attempt = 0

        while len(generated_sequences) < n_proposals and attempt < max_attempts:
            try:
                # Run optimization
                result = generator.generate()

                # Extract sequences and energies
                proposals = result['proposals']  # Shape: (batch_size, 4, length)
                energies = result['energies']   # Shape: (batch_size,)

                # Convert tensors to sequences
                for i in range(proposals.shape[0]):
                    # Convert one-hot to sequence
                    seq_tensor = proposals[i]  # Shape: (4, length)
                    seq_indices = torch.argmax(seq_tensor, dim=0)
                    nucleotides = ['A', 'C', 'G', 'T']
                    sequence = ''.join([nucleotides[idx] for idx in seq_indices])

                    energy_val = energies[i].item()

                    # Apply energy threshold filter
                    if energy_val <= energy_threshold:
                        generated_sequences.append(sequence)
                        generated_energies.append(energy_val)

                        if len(generated_sequences) >= n_proposals:
                            break

            except Exception as e:
                print(f"Generation attempt {attempt + 1} failed: {e}")

            attempt += 1

        # Create results dataframe
        results_df = pd.DataFrame({
            'sequence': generated_sequences[:n_proposals],
            'energy': generated_energies[:n_proposals]
        })

        # Sort by energy (best first)
        results_df = results_df.sort_values('energy', ascending=True)

        # Save if requested
        if output_file:
            results_df.to_csv(output_file, index=False)

        # Calculate statistics
        stats = {
            "total_generated": len(generated_sequences),
            "target_proposals": n_proposals,
            "success_rate": len(generated_sequences) / max(1, attempt * batch_size),
            "attempts_used": attempt,
            "energy_stats": {
                "mean": float(np.mean(generated_energies)) if generated_energies else None,
                "std": float(np.std(generated_energies)) if generated_energies else None,
                "min": float(np.min(generated_energies)) if generated_energies else None,
                "max": float(np.max(generated_energies)) if generated_energies else None
            }
        }

        return {
            "status": "success",
            "message": f"Generated {len(generated_sequences)} sequences using Fast SeqProp",
            "sequences": results_df.to_dict('records'),
            "statistics": stats,
            "parameters": {
                "algorithm": "FastSeqProp",
                "target_feature": target_feature,
                "length": length,
                "n_steps": n_steps,
                "learning_rate": learning_rate
            },
            "output_file": output_file
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Fast SeqProp generation failed: {str(e)}"
        }

@mcp.tool()
def generate_sequences_simulated_annealing(
    model_path: str,
    target_feature: int = 0,
    length: int = 200,
    n_proposals: int = 1000,
    n_steps: int = 2000,
    n_positions: int = 5,
    batch_size: int = 256,
    a_min: float = -2.0,
    a_max: float = 6.0,
    bending_factor: float = 0.0,
    gamma: float = 0.501,
    energy_threshold: float = -0.5,
    max_attempts: int = 40,
    output_file: str = None
) -> dict:
    """
    Generate DNA sequences using Simulated Annealing algorithm.

    Args:
        model_path: Path to pre-trained oracle model
        target_feature: Index of target cell type/feature
        length: Target sequence length
        n_proposals: Number of sequences to generate
        n_steps: Number of optimization steps per attempt
        n_positions: Number of positions to mutate simultaneously
        batch_size: Batch size for optimization
        a_min: Minimum energy threshold
        a_max: Maximum energy threshold
        bending_factor: Energy function bending factor
        gamma: Temperature decay parameter
        energy_threshold: Threshold for accepting sequences
        max_attempts: Maximum optimization attempts
        output_file: Optional path to save generated sequences

    Returns:
        Dictionary with generated sequences and statistics
    """
    try:
        # Load oracle model
        model_info = load_model(model_path)
        model = model_info["model"]
        model.eval()

        # Initialize parameters
        params = BasicParameters(
            batch_size=batch_size,
            n_channels=4,
            length=length
        )

        # Initialize energy function
        energy = MinGapEnergy(
            model=model,
            target_feature=target_feature,
            bending_factor=bending_factor,
            a_min=a_min,
            a_max=a_max
        )

        # Initialize generator
        generator = SimulatedAnnealing(
            parameters=params,
            energy=energy,
            n_steps=n_steps,
            n_positions=n_positions,
            a=1.0,
            b=1.0,
            gamma=gamma
        )

        # Generate sequences
        generated_sequences = []
        generated_energies = []
        acceptance_rates = []
        attempt = 0

        while len(generated_sequences) < n_proposals and attempt < max_attempts:
            try:
                # Run optimization
                result = generator.generate()

                # Extract results
                proposals = result['proposals']
                energies = result['energies']
                acceptance_rate = result.get('acceptance_rate', 0.0)
                acceptance_rates.append(acceptance_rate)

                # Process proposals
                for i in range(proposals.shape[0]):
                    seq_tensor = proposals[i]
                    seq_indices = torch.argmax(seq_tensor, dim=0)
                    nucleotides = ['A', 'C', 'G', 'T']
                    sequence = ''.join([nucleotides[idx] for idx in seq_indices])

                    energy_val = energies[i].item()

                    if energy_val <= energy_threshold:
                        generated_sequences.append(sequence)
                        generated_energies.append(energy_val)

                        if len(generated_sequences) >= n_proposals:
                            break

            except Exception as e:
                print(f"Generation attempt {attempt + 1} failed: {e}")

            attempt += 1

        # Create results dataframe
        results_df = pd.DataFrame({
            'sequence': generated_sequences[:n_proposals],
            'energy': generated_energies[:n_proposals]
        })
        results_df = results_df.sort_values('energy', ascending=True)

        # Save if requested
        if output_file:
            results_df.to_csv(output_file, index=False)

        # Calculate statistics
        stats = {
            "total_generated": len(generated_sequences),
            "target_proposals": n_proposals,
            "attempts_used": attempt,
            "average_acceptance_rate": float(np.mean(acceptance_rates)) if acceptance_rates else None,
            "energy_stats": {
                "mean": float(np.mean(generated_energies)) if generated_energies else None,
                "std": float(np.std(generated_energies)) if generated_energies else None,
                "min": float(np.min(generated_energies)) if generated_energies else None,
                "max": float(np.max(generated_energies)) if generated_energies else None
            }
        }

        return {
            "status": "success",
            "message": f"Generated {len(generated_sequences)} sequences using Simulated Annealing",
            "sequences": results_df.to_dict('records'),
            "statistics": stats,
            "parameters": {
                "algorithm": "SimulatedAnnealing",
                "target_feature": target_feature,
                "length": length,
                "n_steps": n_steps,
                "n_positions": n_positions,
                "gamma": gamma
            },
            "output_file": output_file
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Simulated Annealing generation failed: {str(e)}"
        }

@mcp.tool()
def compare_generation_algorithms(
    model_path: str,
    target_feature: int = 0,
    length: int = 200,
    n_proposals: int = 100,
    output_dir: str = None
) -> dict:
    """
    Compare multiple sequence generation algorithms on the same task.

    Args:
        model_path: Path to pre-trained oracle model
        target_feature: Index of target cell type/feature
        length: Target sequence length
        n_proposals: Number of sequences to generate with each algorithm
        output_dir: Directory to save comparison results

    Returns:
        Dictionary with comparative results
    """
    try:
        algorithms = ['FastSeqProp', 'SimulatedAnnealing']
        results = {}

        # Fast SeqProp
        try:
            fsp_result = generate_sequences_fast_seqprop(
                model_path=model_path,
                target_feature=target_feature,
                length=length,
                n_proposals=n_proposals,
                output_file=os.path.join(output_dir, 'fastseqprop.csv') if output_dir else None
            )
            results['FastSeqProp'] = fsp_result
        except Exception as e:
            results['FastSeqProp'] = {"status": "error", "message": str(e)}

        # Simulated Annealing
        try:
            sa_result = generate_sequences_simulated_annealing(
                model_path=model_path,
                target_feature=target_feature,
                length=length,
                n_proposals=n_proposals,
                output_file=os.path.join(output_dir, 'simulated_annealing.csv') if output_dir else None
            )
            results['SimulatedAnnealing'] = sa_result
        except Exception as e:
            results['SimulatedAnnealing'] = {"status": "error", "message": str(e)}

        # Compare statistics
        comparison = {
            "algorithms_tested": list(results.keys()),
            "target_proposals": n_proposals,
            "success_summary": {}
        }

        for alg, result in results.items():
            if result.get("status") == "success":
                stats = result.get("statistics", {})
                comparison["success_summary"][alg] = {
                    "sequences_generated": stats.get("total_generated", 0),
                    "success_rate": stats.get("success_rate", 0.0),
                    "best_energy": stats.get("energy_stats", {}).get("min"),
                    "mean_energy": stats.get("energy_stats", {}).get("mean")
                }
            else:
                comparison["success_summary"][alg] = {"error": result.get("message", "Unknown error")}

        return {
            "status": "success",
            "message": f"Compared {len(algorithms)} algorithms",
            "detailed_results": results,
            "comparison": comparison,
            "output_directory": output_dir
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Algorithm comparison failed: {str(e)}"
        }

if __name__ == "__main__":
    # Run as standalone script
    parser = argparse.ArgumentParser(description="Generate DNA sequences with CODA")
    parser.add_argument("--model-path", required=True, help="Path to model artifact")
    parser.add_argument("--algorithm", default="FastSeqProp", choices=["FastSeqProp", "SimulatedAnnealing"], help="Generation algorithm")
    parser.add_argument("--target-feature", type=int, default=0, help="Target feature index")
    parser.add_argument("--length", type=int, default=200, help="Sequence length")
    parser.add_argument("--n-proposals", type=int, default=1000, help="Number of sequences to generate")
    parser.add_argument("--output-file", help="Output CSV file")

    args = parser.parse_args()

    if args.algorithm == "FastSeqProp":
        result = generate_sequences_fast_seqprop(
            model_path=args.model_path,
            target_feature=args.target_feature,
            length=args.length,
            n_proposals=args.n_proposals,
            output_file=args.output_file
        )
    elif args.algorithm == "SimulatedAnnealing":
        result = generate_sequences_simulated_annealing(
            model_path=args.model_path,
            target_feature=args.target_feature,
            length=args.length,
            n_proposals=args.n_proposals,
            output_file=args.output_file
        )

    print(f"Generation result: {result}")
else:
    # Run as MCP server if FastMCP is available
    if HAS_FASTMCP:
        mcp.run()
    else:
        print("FastMCP not available. Script can only run in standalone mode.")
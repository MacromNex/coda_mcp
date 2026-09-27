#!/usr/bin/env python3
"""Debug submit function issue."""

import sys
import os
from pathlib import Path

# Add project paths
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "src"))

def test_submit_debug():
    """Debug the submit function."""
    try:
        from src.server import submit_dna_sequence_generation
        print(f"Imported submit function: {submit_dna_sequence_generation}")
        print(f"Function type: {type(submit_dna_sequence_generation)}")

        # Check if it has .fn attribute
        if hasattr(submit_dna_sequence_generation, 'fn'):
            print("Has .fn attribute")
            fn = submit_dna_sequence_generation.fn
            print(f"Function: {fn}")

            print("\nCalling function...")
            result = fn(
                algorithm='MockGeneration',
                length=50,
                n_proposals=2
            )
            print(f"Result: {result}")
            print(f"Result type: {type(result)}")

        else:
            print("No .fn attribute - trying direct call")
            result = submit_dna_sequence_generation(
                algorithm='MockGeneration',
                length=50,
                n_proposals=2
            )
            print(f"Direct result: {result}")

        return result

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return None

if __name__ == "__main__":
    test_submit_debug()
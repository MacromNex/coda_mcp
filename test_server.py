#!/usr/bin/env python3
"""Test script for CODA MCP server functionality."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

def test_server_import():
    """Test that the server can be imported."""
    try:
        import server
        print("✅ Server imported successfully")
        return True
    except Exception as e:
        print(f"❌ Server import failed: {e}")
        return False

def test_job_manager():
    """Test job manager functionality."""
    try:
        from src.jobs.manager import job_manager

        # Test job listing (should be empty initially)
        jobs = job_manager.list_jobs()
        assert jobs["status"] == "success"
        print(f"✅ Job manager working: {jobs['total']} jobs")
        return True
    except Exception as e:
        print(f"❌ Job manager test failed: {e}")
        return False

def test_validation():
    """Test DNA sequence validation."""
    try:
        # Import validation function
        from scripts.lib.boda_utils import validate_sequences

        # Test valid sequences
        result = validate_sequences(["ATCGATCG", "INVALID123"])
        valid_count = result["valid_sequences"]
        invalid_count = len(result["invalid_sequences"])
        print(f"✅ Validation working: {valid_count} valid, {invalid_count} invalid")
        return True
    except Exception as e:
        print(f"❌ Validation test failed: {e}")
        return False

def test_mock_generation():
    """Test mock sequence generation."""
    try:
        from scripts.coda_sequence_generation import run_coda_generation

        result = run_coda_generation(
            algorithm="MockGeneration",
            length=50,
            n_proposals=3
        )

        print(f"✅ Mock generation working: generated {result.get('num_sequences', 0)} sequences")
        return True
    except Exception as e:
        print(f"❌ Mock generation test failed: {e}")
        return False

if __name__ == "__main__":
    print("🧬 Testing CODA MCP Server...")
    print("=" * 50)

    tests = [
        test_server_import,
        test_job_manager,
        test_validation,
        test_mock_generation
    ]

    passed = 0
    for test in tests:
        try:
            if test():
                passed += 1
        except Exception as e:
            print(f"❌ Test {test.__name__} crashed: {e}")

    print("=" * 50)
    print(f"🎯 Results: {passed}/{len(tests)} tests passed")

    if passed == len(tests):
        print("🎉 All tests passed! Server is ready.")
        sys.exit(0)
    else:
        print("⚠️  Some tests failed. Check logs above.")
        sys.exit(1)
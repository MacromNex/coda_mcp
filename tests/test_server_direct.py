#!/usr/bin/env python3
"""Direct test of CODA MCP server without subprocess."""

import sys
import os
from pathlib import Path

# Add project paths
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "src"))

def test_server_import():
    """Test server import and basic functionality."""
    try:
        from src.server import mcp
        print(f"✓ Server import: SUCCESS")
        print(f"  Server name: {mcp.name}")
        print(f"  Tools available: {len(mcp._tool_manager._tools)}")
        return True
    except Exception as e:
        print(f"✗ Server import: FAILED - {e}")
        return False

def test_tool_listing():
    """Test tool listing."""
    try:
        from src.server import mcp
        tools = list(mcp._tool_manager._tools.keys())
        expected_tools = [
            "predict_dna_activity",
            "generate_dna_sequences",
            "submit_dna_activity_prediction",
            "submit_dna_sequence_generation",
            "get_job_status",
            "list_jobs",
            "validate_dna_sequences",
            "get_coda_info"
        ]

        missing = [tool for tool in expected_tools if tool not in tools]
        if missing:
            print(f"✗ Tool listing: FAILED - Missing tools: {missing}")
            return False
        else:
            print(f"✓ Tool listing: SUCCESS - Found {len(tools)} tools")
            return True
    except Exception as e:
        print(f"✗ Tool listing: FAILED - {e}")
        return False

def test_get_coda_info():
    """Test get_coda_info tool."""
    try:
        from src.server import mcp
        result = mcp._tool_manager._tools['get_coda_info'].run({})
        if result.get('status') == 'success':
            print("✓ get_coda_info: SUCCESS")
            return True
        else:
            print(f"✗ get_coda_info: FAILED - {result.get('error', 'Unknown error')}")
            return False
    except Exception as e:
        print(f"✗ get_coda_info: FAILED - {e}")
        return False

def test_validate_sequences():
    """Test sequence validation."""
    try:
        from src.server import mcp
        result = mcp._tool_manager._tools['validate_dna_sequences'].run({'sequences': ['ATCGATCG', 'GGCCTTAA', 'INVALID123']})
        if result.get('status') == 'success':
            valid = result.get('valid_sequences', 0)
            invalid = result.get('invalid_sequences', 0)
            print(f"✓ validate_sequences: SUCCESS - {valid} valid, {invalid} invalid")
            return True
        else:
            print(f"✗ validate_sequences: FAILED - {result.get('error', 'Unknown error')}")
            return False
    except Exception as e:
        print(f"✗ validate_sequences: FAILED - {e}")
        return False

def test_mock_generation():
    """Test DNA sequence generation with mock algorithm."""
    try:
        from src.server import mcp
        result = mcp._tool_manager._tools['generate_dna_sequences'].run({
            'algorithm': 'MockGeneration',
            'length': 100,
            'n_proposals': 3
        })
        if result.get('status') == 'success':
            sequences = result.get('sequences', [])
            print(f"✓ mock_generation: SUCCESS - Generated {len(sequences)} sequences")
            return True
        else:
            print(f"✗ mock_generation: FAILED - {result.get('error', 'Unknown error')}")
            return False
    except Exception as e:
        print(f"✗ mock_generation: FAILED - {e}")
        return False

def test_job_manager():
    """Test job manager functionality."""
    try:
        from jobs.manager import job_manager
        result = job_manager.list_jobs()
        if isinstance(result, dict) and 'jobs' in result:
            jobs_count = len(result.get('jobs', []))
            print(f"✓ job_manager: SUCCESS - Found {jobs_count} jobs")
            return True
        else:
            print(f"✗ job_manager: FAILED - Invalid response")
            return False
    except Exception as e:
        print(f"✗ job_manager: FAILED - {e}")
        return False

def test_predict_validation_only():
    """Test DNA prediction in validation-only mode."""
    try:
        from src.server import mcp
        result = mcp._tool_manager._tools['predict_dna_activity'].run({
            'sequences': ['ATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCG'],
            'validate_only': True  # Only validate, don't run inference
        })
        if result.get('status') == 'success':
            print("✓ predict_validation: SUCCESS")
            return True
        else:
            print(f"✗ predict_validation: FAILED - {result.get('error', 'Unknown error')}")
            return False
    except Exception as e:
        print(f"✗ predict_validation: FAILED - {e}")
        return False

def main():
    """Run all tests."""
    print("=" * 60)
    print("CODA MCP Server Direct Test Suite")
    print("=" * 60)

    tests = [
        ("Server Import", test_server_import),
        ("Tool Listing", test_tool_listing),
        ("Get CODA Info", test_get_coda_info),
        ("Validate Sequences", test_validate_sequences),
        ("Mock Generation", test_mock_generation),
        ("Job Manager", test_job_manager),
        ("Predict Validation", test_predict_validation_only),
    ]

    passed = 0
    total = len(tests)

    for test_name, test_func in tests:
        print(f"\n--- {test_name} ---")
        if test_func():
            passed += 1

    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    print(f"Total: {total}")
    print(f"Passed: {passed}")
    print(f"Failed: {total - passed}")
    print(f"Success Rate: {passed/total*100:.1f}%")

    if passed == total:
        print("\n🎉 All tests PASSED!")
        return 0
    else:
        print(f"\n❌ {total - passed} test(s) FAILED!")
        return 1

if __name__ == "__main__":
    sys.exit(main())
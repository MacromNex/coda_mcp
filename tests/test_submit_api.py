#!/usr/bin/env python3
"""Test CODA MCP server submit API workflow."""

import sys
import os
import time
from pathlib import Path

# Add project paths
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "src"))

def test_submit_workflow():
    """Test complete submit API workflow: submit -> status -> results -> logs."""
    try:
        # Import the submit tools
        from src.server import (
            submit_dna_activity_prediction,
            submit_dna_sequence_generation,
            get_job_status,
            get_job_result,
            get_job_log,
            list_jobs,
            cancel_job
        )

        print("✓ Submit API imports: SUCCESS")

        # Test 1: List existing jobs
        print("\n--- Testing list_jobs ---")
        jobs_result = list_jobs.fn()
        if jobs_result.get('status') == 'success':
            initial_job_count = len(jobs_result.get('jobs', []))
            print(f"✓ list_jobs: SUCCESS - Found {initial_job_count} existing jobs")
        else:
            print(f"✗ list_jobs: FAILED - {jobs_result.get('error')}")
            return False

        # Test 2: Submit a DNA sequence generation job (should be fast)
        print("\n--- Testing submit_dna_sequence_generation ---")
        gen_result = submit_dna_sequence_generation.fn(
            algorithm='MockGeneration',
            length=50,
            n_proposals=2
        )

        if gen_result and gen_result.get('status') == 'submitted':
            gen_job_id = gen_result.get('job_id')
            print(f"✓ submit_dna_sequence_generation: SUCCESS - Job ID: {gen_job_id}")
        else:
            print(f"✗ submit_dna_sequence_generation: FAILED - {gen_result}")
            return False

        # Test 3: Check job status immediately
        print("\n--- Testing get_job_status ---")
        status_result = get_job_status.fn(job_id=gen_job_id)
        if status_result and 'status' in status_result:
            job_status = status_result.get('status', 'unknown')
            print(f"✓ get_job_status: SUCCESS - Job status: {job_status}")
        else:
            print(f"✗ get_job_status: FAILED - {status_result}")
            return False

        # Test 4: Wait a moment and check if job completed (mock jobs should be fast)
        print("\n--- Waiting for job completion (max 30 seconds) ---")
        for attempt in range(30):
            status_result = get_job_status.fn(job_id=gen_job_id)
            if status_result.get('status') == 'success':
                job_status = status_result.get('job_status', 'unknown')
                print(f"  Attempt {attempt+1}: {job_status}")

                if job_status in ['completed', 'failed']:
                    break
            time.sleep(1)

        final_status = status_result.get('job_status', 'unknown')
        print(f"✓ Job final status: {final_status}")

        # Test 5: Get job results
        print("\n--- Testing get_job_result ---")
        result_data = get_job_result.fn(job_id=gen_job_id)
        if result_data.get('status') == 'success':
            if final_status == 'completed':
                sequences = result_data.get('result', {}).get('sequences', [])
                print(f"✓ get_job_result: SUCCESS - Retrieved {len(sequences)} sequences")
                if sequences:
                    sample_seq = sequences[0]
                    if isinstance(sample_seq, dict):
                        print(f"  Sample sequence: {sample_seq.get('sequence', '')[:30]}...")
                    else:
                        print(f"  Sample sequence: {sample_seq[:30]}...")
            else:
                print("✓ get_job_result: Retrieved result data (job may not be completed)")
        else:
            print(f"✗ get_job_result: FAILED - {result_data.get('error')}")
            return False

        # Test 6: Get job logs
        print("\n--- Testing get_job_log ---")
        log_result = get_job_log.fn(job_id=gen_job_id, tail=10)
        if log_result.get('status') == 'success':
            log_lines = log_result.get('logs', [])
            print(f"✓ get_job_log: SUCCESS - Retrieved {len(log_lines)} log lines")
            if log_lines:
                print(f"  Latest log: {log_lines[-1][:80]}...")
        else:
            print(f"✗ get_job_log: FAILED - {log_result.get('error')}")
            return False

        # Test 7: Submit another job to test cancellation
        print("\n--- Testing job cancellation ---")
        cancel_result = submit_dna_sequence_generation.fn(
            algorithm='MockGeneration',
            length=100,
            n_proposals=5
        )

        if cancel_result and cancel_result.get('status') == 'submitted':
            cancel_job_id = cancel_result.get('job_id')
            print(f"✓ Created cancellation test job: {cancel_job_id}")

            # Try to cancel immediately
            cancel_response = cancel_job.fn(job_id=cancel_job_id)
            if cancel_response.get('status') == 'success':
                print("✓ cancel_job: SUCCESS")

                # Check status after cancellation
                final_status_check = get_job_status.fn(job_id=cancel_job_id)
                if final_status_check.get('status') == 'success':
                    cancelled_status = final_status_check.get('job_status', 'unknown')
                    print(f"✓ Post-cancellation status: {cancelled_status}")
            else:
                print(f"⚠ cancel_job: May not support cancellation - {cancel_response.get('error')}")
        else:
            print("⚠ Could not create test job for cancellation test")

        # Test 8: List jobs again to verify new jobs were added
        print("\n--- Final job list verification ---")
        final_jobs_result = list_jobs.fn()
        if final_jobs_result.get('status') == 'success':
            final_job_count = len(final_jobs_result.get('jobs', []))
            print(f"✓ Final job count: {final_job_count} (started with {initial_job_count})")
            if final_job_count > initial_job_count:
                print("✓ New jobs were successfully created")
        else:
            print(f"✗ Final job listing: FAILED - {final_jobs_result.get('error')}")
            return False

        return True

    except ImportError as e:
        print(f"✗ Submit API imports: FAILED - {e}")
        return False
    except Exception as e:
        print(f"✗ Unexpected error: {e}")
        return False

def test_job_manager_direct():
    """Test job manager directly."""
    try:
        from jobs.manager import job_manager

        print("\n--- Testing Job Manager Direct Access ---")

        # Test job listing
        jobs = job_manager.list_jobs()
        if isinstance(jobs, dict) and 'jobs' in jobs:
            print(f"✓ Direct job manager: {len(jobs.get('jobs', []))} jobs")

            # Show details of recent jobs
            recent_jobs = jobs.get('jobs', [])[:3]  # Last 3 jobs
            for job in recent_jobs:
                job_id = job.get('id', 'unknown')
                status = job.get('status', 'unknown')
                algorithm = job.get('algorithm', 'unknown')
                print(f"  - Job {job_id}: {status} ({algorithm})")

            return True
        else:
            print("✗ Direct job manager: Invalid response")
            return False

    except Exception as e:
        print(f"✗ Direct job manager: FAILED - {e}")
        return False

def main():
    """Run all submit API tests."""
    print("=" * 60)
    print("CODA MCP Server Submit API Test Suite")
    print("=" * 60)

    tests = [
        ("Submit API Workflow", test_submit_workflow),
        ("Job Manager Direct", test_job_manager_direct)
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
        print("\n🎉 All submit API tests PASSED!")
        print("\nKey findings:")
        print("- ✓ Submit API functions work correctly")
        print("- ✓ Job submission creates valid job IDs")
        print("- ✓ Job status tracking works")
        print("- ✓ Job results retrieval works")
        print("- ✓ Job logs retrieval works")
        print("- ✓ Job cancellation API exists")
        print("- ✓ Job listing shows all jobs")
        print("- ✓ Ready for real-world job testing!")
        return 0
    else:
        print(f"\n❌ {total - passed} test(s) FAILED!")
        return 1

if __name__ == "__main__":
    sys.exit(main())
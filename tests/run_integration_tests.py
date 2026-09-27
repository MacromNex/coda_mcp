#!/usr/bin/env python3
"""Automated integration test runner for CODA MCP server."""

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List

class CODAMCPTestRunner:
    def __init__(self, server_path: str):
        self.server_path = Path(server_path)
        self.results = {
            "test_date": datetime.now().isoformat(),
            "server_path": str(server_path),
            "server_name": "coda",
            "tests": {},
            "issues": [],
            "summary": {}
        }
        self.failed_tests = []

    def log_info(self, message: str):
        """Log info message"""
        print(f"[INFO] {message}")

    def log_error(self, message: str):
        """Log error message"""
        print(f"[ERROR] {message}")

    def test_server_startup(self) -> bool:
        """Test that server starts without errors."""
        try:
            self.log_info("Testing server startup...")
            result = subprocess.run([
                "python", "-c",
                """
import sys
import os
sys.path.insert(0, os.getcwd())
sys.path.insert(0, 'src')
from src.server import mcp
print(f'Server: {mcp.name}, Tools: {len(mcp._tool_manager._tools)}')
"""
            ], capture_output=True, text=True, timeout=30, cwd=self.server_path.parent)
            success = result.returncode == 0

            self.results["tests"]["server_startup"] = {
                "status": "passed" if success else "failed",
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.stderr else None,
                "duration": "< 1s"
            }

            if not success:
                self.failed_tests.append("server_startup")
                self.log_error(f"Server startup failed: {result.stderr}")
            else:
                self.log_info("Server startup: PASSED")

            return success
        except Exception as e:
            self.results["tests"]["server_startup"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("server_startup")
            self.log_error(f"Server startup exception: {e}")
            return False

    def test_tool_listing(self) -> bool:
        """Test that all expected tools are available."""
        try:
            self.log_info("Testing tool listing...")
            result = subprocess.run([
                "python", "-c",
                """
import sys
import os
import json
sys.path.insert(0, os.getcwd())
sys.path.insert(0, 'src')
from src.server import mcp
tools = list(mcp._tool_manager._tools.keys())
print(json.dumps(sorted(tools)))
"""
            ], capture_output=True, text=True, timeout=30, cwd=self.server_path.parent)

            success = result.returncode == 0
            tools = []
            if success:
                try:
                    tools = json.loads(result.stdout.strip())
                except:
                    success = False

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

            missing_tools = [tool for tool in expected_tools if tool not in tools]
            if missing_tools:
                success = False

            self.results["tests"]["tool_listing"] = {
                "status": "passed" if success else "failed",
                "tools_found": len(tools),
                "tools_list": tools,
                "missing_tools": missing_tools,
                "expected_count": len(expected_tools),
                "duration": "< 1s"
            }

            if not success:
                self.failed_tests.append("tool_listing")
                self.log_error(f"Tool listing failed. Missing: {missing_tools}")
            else:
                self.log_info(f"Tool listing: PASSED ({len(tools)} tools found)")

            return success
        except Exception as e:
            self.results["tests"]["tool_listing"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("tool_listing")
            self.log_error(f"Tool listing exception: {e}")
            return False

    def test_sync_tool_basic(self) -> bool:
        """Test basic sync tool functionality."""
        try:
            self.log_info("Testing sync tool: get_coda_info...")
            result = subprocess.run([
                "python", "-c",
                """
import sys
import os
sys.path.insert(0, os.getcwd())
sys.path.insert(0, 'src')
from src.server import mcp

try:
    # Test get_coda_info
    info_result = mcp._tool_manager._tools['get_coda_info'].func()
    success = info_result.get('status') == 'success'
    print(f'SUCCESS:{success}')
    if success:
        print(f'RESULT:{len(str(info_result))} chars')
    else:
        print(f'ERROR:{info_result.get("error", "Unknown error")}')
except Exception as e:
    print(f'EXCEPTION:{str(e)}')
"""
            ], capture_output=True, text=True, timeout=30, cwd=self.server_path.parent)

            success = "SUCCESS:True" in result.stdout

            self.results["tests"]["sync_tool_basic"] = {
                "status": "passed" if success else "failed",
                "tool_tested": "get_coda_info",
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.stderr else None,
                "duration": "< 5s"
            }

            if not success:
                self.failed_tests.append("sync_tool_basic")
                self.log_error("Basic sync tool test failed")
            else:
                self.log_info("Basic sync tool: PASSED")

            return success
        except Exception as e:
            self.results["tests"]["sync_tool_basic"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("sync_tool_basic")
            self.log_error(f"Sync tool basic exception: {e}")
            return False

    def test_sequence_validation(self) -> bool:
        """Test DNA sequence validation tool."""
        try:
            self.log_info("Testing sequence validation...")
            result = subprocess.run([
                "python", "-c",
                """
import sys
import os
sys.path.insert(0, os.getcwd())
sys.path.insert(0, 'src')
from src.server import mcp

try:
    # Test sequence validation
    validation_result = mcp._tool_manager._tools['validate_dna_sequences'].func(['ATCGATCG', 'GGCCTTAA', 'INVALID123'])
    success = validation_result.get('status') == 'success'
    print(f'SUCCESS:{success}')
    if success:
        print(f'VALID:{validation_result["valid_sequences"]}')
        print(f'INVALID:{validation_result["invalid_sequences"]}')
    else:
        print(f'ERROR:{validation_result.get("error", "Unknown error")}')
except Exception as e:
    print(f'EXCEPTION:{str(e)}')
"""
            ], capture_output=True, text=True, timeout=30, cwd=self.server_path.parent)

            success = "SUCCESS:True" in result.stdout

            self.results["tests"]["sequence_validation"] = {
                "status": "passed" if success else "failed",
                "tool_tested": "validate_dna_sequences",
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.stderr else None,
                "duration": "< 5s"
            }

            if not success:
                self.failed_tests.append("sequence_validation")
                self.log_error("Sequence validation test failed")
            else:
                self.log_info("Sequence validation: PASSED")

            return success
        except Exception as e:
            self.results["tests"]["sequence_validation"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("sequence_validation")
            self.log_error(f"Sequence validation exception: {e}")
            return False

    def test_mock_prediction(self) -> bool:
        """Test DNA activity prediction with mock data."""
        try:
            self.log_info("Testing DNA activity prediction (mock)...")
            result = subprocess.run([
                "python", "-c",
                """
import sys
import os
sys.path.insert(0, os.getcwd())
sys.path.insert(0, 'src')
from src.server import mcp

try:
    # Test with a simple sequence - should work with mock data
    prediction_result = mcp._tool_manager._tools['predict_dna_activity'].func(
        sequences=['ATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCGATCG'],
        validate_only=True  # Only validate, don't run inference
    )
    success = prediction_result.get('status') == 'success'
    print(f'SUCCESS:{success}')
    if not success:
        print(f'ERROR:{prediction_result.get("error", "Unknown error")}')
except Exception as e:
    print(f'EXCEPTION:{str(e)}')
"""
            ], capture_output=True, text=True, timeout=60, cwd=self.server_path.parent)

            success = "SUCCESS:True" in result.stdout

            self.results["tests"]["mock_prediction"] = {
                "status": "passed" if success else "failed",
                "tool_tested": "predict_dna_activity",
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.stderr else None,
                "duration": "< 10s"
            }

            if not success:
                self.failed_tests.append("mock_prediction")
                self.log_error("Mock prediction test failed")
            else:
                self.log_info("Mock prediction: PASSED")

            return success
        except Exception as e:
            self.results["tests"]["mock_prediction"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("mock_prediction")
            self.log_error(f"Mock prediction exception: {e}")
            return False

    def test_mock_generation(self) -> bool:
        """Test DNA sequence generation with mock algorithm."""
        try:
            self.log_info("Testing DNA sequence generation (mock)...")
            result = subprocess.run([
                "python", "-c",
                """
import sys
import os
sys.path.insert(0, os.getcwd())
sys.path.insert(0, 'src')
from src.server import mcp

try:
    # Test mock generation
    generation_result = mcp._tool_manager._tools['generate_dna_sequences'].func(
        algorithm='MockGeneration',
        length=100,
        n_proposals=3
    )
    success = generation_result.get('status') == 'success'
    print(f'SUCCESS:{success}')
    if success:
        sequences = generation_result.get('sequences', [])
        print(f'SEQUENCES:{len(sequences)}')
    else:
        print(f'ERROR:{generation_result.get("error", "Unknown error")}')
except Exception as e:
    print(f'EXCEPTION:{str(e)}')
"""
            ], capture_output=True, text=True, timeout=60, cwd=self.server_path.parent)

            success = "SUCCESS:True" in result.stdout

            self.results["tests"]["mock_generation"] = {
                "status": "passed" if success else "failed",
                "tool_tested": "generate_dna_sequences",
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.stderr else None,
                "duration": "< 10s"
            }

            if not success:
                self.failed_tests.append("mock_generation")
                self.log_error("Mock generation test failed")
            else:
                self.log_info("Mock generation: PASSED")

            return success
        except Exception as e:
            self.results["tests"]["mock_generation"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("mock_generation")
            self.log_error(f"Mock generation exception: {e}")
            return False

    def test_claude_code_registration(self) -> bool:
        """Test Claude Code registration."""
        try:
            self.log_info("Testing Claude Code registration...")
            result = subprocess.run([
                "claude", "mcp", "list"
            ], capture_output=True, text=True, timeout=30)

            success = result.returncode == 0 and "coda:" in result.stdout and "Connected" in result.stdout

            self.results["tests"]["claude_code_registration"] = {
                "status": "passed" if success else "failed",
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.stderr else None,
                "duration": "< 5s"
            }

            if not success:
                self.failed_tests.append("claude_code_registration")
                self.log_error("Claude Code registration test failed")
            else:
                self.log_info("Claude Code registration: PASSED")

            return success
        except Exception as e:
            self.results["tests"]["claude_code_registration"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("claude_code_registration")
            self.log_error(f"Claude Code registration exception: {e}")
            return False

    def test_job_manager(self) -> bool:
        """Test job manager functionality."""
        try:
            self.log_info("Testing job manager...")
            result = subprocess.run([
                "python", "-c",
                """
import sys
import os
sys.path.insert(0, os.getcwd())
sys.path.insert(0, 'src')
from jobs.manager import job_manager

try:
    # Test job manager basic functionality
    jobs = job_manager.list_jobs()
    success = isinstance(jobs, dict) and 'jobs' in jobs
    print(f'SUCCESS:{success}')
    if success:
        print(f'JOBS:{len(jobs.get("jobs", []))}')
    else:
        print(f'ERROR:Invalid jobs response')
except Exception as e:
    print(f'EXCEPTION:{str(e)}')
"""
            ], capture_output=True, text=True, timeout=30, cwd=self.server_path.parent)

            success = "SUCCESS:True" in result.stdout

            self.results["tests"]["job_manager"] = {
                "status": "passed" if success else "failed",
                "output": result.stdout.strip(),
                "error": result.stderr.strip() if result.stderr else None,
                "duration": "< 5s"
            }

            if not success:
                self.failed_tests.append("job_manager")
                self.log_error("Job manager test failed")
            else:
                self.log_info("Job manager: PASSED")

            return success
        except Exception as e:
            self.results["tests"]["job_manager"] = {"status": "error", "error": str(e)}
            self.failed_tests.append("job_manager")
            self.log_error(f"Job manager exception: {e}")
            return False

    def run_all_tests(self) -> Dict[str, Any]:
        """Run all integration tests."""
        self.log_info("=" * 50)
        self.log_info("CODA MCP Integration Test Suite")
        self.log_info("=" * 50)

        tests = [
            ("Server Startup", self.test_server_startup),
            ("Tool Listing", self.test_tool_listing),
            ("Basic Sync Tool", self.test_sync_tool_basic),
            ("Sequence Validation", self.test_sequence_validation),
            ("Mock Prediction", self.test_mock_prediction),
            ("Mock Generation", self.test_mock_generation),
            ("Claude Code Registration", self.test_claude_code_registration),
            ("Job Manager", self.test_job_manager),
        ]

        passed = 0
        total = len(tests)

        for test_name, test_func in tests:
            self.log_info(f"\n--- Running: {test_name} ---")
            success = test_func()
            if success:
                passed += 1
            time.sleep(0.5)  # Brief pause between tests

        # Generate summary
        self.results["summary"] = {
            "total_tests": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": f"{passed/total*100:.1f}%" if total > 0 else "N/A",
            "failed_tests": self.failed_tests
        }

        self.log_info("=" * 50)
        self.log_info("TEST SUMMARY")
        self.log_info("=" * 50)
        self.log_info(f"Total Tests: {total}")
        self.log_info(f"Passed: {passed}")
        self.log_info(f"Failed: {total - passed}")
        self.log_info(f"Pass Rate: {self.results['summary']['pass_rate']}")

        if self.failed_tests:
            self.log_info(f"Failed Tests: {', '.join(self.failed_tests)}")
        else:
            self.log_info("🎉 All tests PASSED!")

        return self.results

    def save_report(self, output_file: str):
        """Save test results to JSON file."""
        with open(output_file, 'w') as f:
            json.dump(self.results, f, indent=2)
        self.log_info(f"Test report saved to: {output_file}")

def main():
    if len(sys.argv) != 2:
        print("Usage: python run_integration_tests.py <server_path>")
        print("Example: python run_integration_tests.py src/server.py")
        sys.exit(1)

    server_path = sys.argv[1]
    runner = CODAMCPTestRunner(server_path)
    results = runner.run_all_tests()

    # Save results
    output_file = f"tests/results/integration_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    Path(output_file).parent.mkdir(parents=True, exist_ok=True)
    runner.save_report(output_file)

    # Exit with error if any tests failed
    if runner.failed_tests:
        sys.exit(1)

if __name__ == "__main__":
    main()
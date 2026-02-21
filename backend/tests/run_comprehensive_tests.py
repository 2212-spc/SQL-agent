"""
Comprehensive Test Runner and Result Analyzer

Executes the full test suite and generates detailed analysis reports
covering all aspects of the multi-source SQL agent.
"""

import subprocess
import sys
import json
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any
import re


class TestResultAnalyzer:
    """Analyzes pytest JSON output and generates comprehensive reports."""

    def __init__(self, json_report_path: str):
        self.json_report_path = json_report_path
        self.results = self._load_results()

    def _load_results(self) -> Dict:
        """Load pytest JSON report."""
        try:
            with open(self.json_report_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            return {"tests": []}

    def generate_report(self) -> str:
        """Generate comprehensive test report."""
        report = []
        report.append("=" * 80)
        report.append("  LANGGRAPH SQLBOT - COMPREHENSIVE TEST REPORT")
        report.append("=" * 80)
        report.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report.append("")

        # Overall summary
        summary = self._get_summary()
        report.append("📊 OVERALL SUMMARY")
        report.append("-" * 80)
        report.append(f"Total Tests:     {summary['total']}")
        report.append(f"✓ Passed:        {summary['passed']} ({summary['pass_rate']:.1f}%)")
        report.append(f"✗ Failed:        {summary['failed']}")
        report.append(f"⊘ Skipped:       {summary['skipped']}")
        report.append(f"⚠ Errors:         {summary['errors']}")
        report.append(f"Total Duration:  {summary['duration']:.2f}s")
        report.append("")

        # Category breakdown
        report.append("📋 TEST CATEGORY BREAKDOWN")
        report.append("-" * 80)
        categories = self._get_category_breakdown()
        for cat, stats in categories.items():
            report.append(f"\n{cat}:")
            report.append(f"  Tests: {stats['total']} | Passed: {stats['passed']} | Failed: {stats['failed']}")
            if stats['avg_duration'] > 0:
                report.append(f"  Avg Duration: {stats['avg_duration']:.2f}s")

        report.append("")

        # Feature coverage
        report.append("✨ FEATURE COVERAGE")
        report.append("-" * 80)
        coverage = self._get_feature_coverage()
        for feature, status in coverage.items():
            icon = "✓" if status else "✗"
            report.append(f"{icon} {feature}")

        report.append("")

        # Failed tests details
        if summary['failed'] > 0:
            report.append("❌ FAILED TESTS DETAILS")
            report.append("-" * 80)
            failed_tests = self._get_failed_tests()
            for test in failed_tests:
                report.append(f"\nTest: {test['name']}")
                report.append(f"Error: {test['error'][:200]}...")
                report.append(f"Duration: {test['duration']:.2f}s")

        report.append("")

        # Performance metrics
        report.append("⚡ PERFORMANCE METRICS")
        report.append("-" * 80)
        perf = self._get_performance_metrics()
        report.append(f"Fastest Test:  {perf['fastest']['name']} ({perf['fastest']['duration']:.2f}s)")
        report.append(f"Slowest Test:  {perf['slowest']['name']} ({perf['slowest']['duration']:.2f}s)")
        report.append(f"Median Duration: {perf['median']:.2f}s")
        report.append("")

        # Recommendations
        report.append("💡 RECOMMENDATIONS")
        report.append("-" * 80)
        recommendations = self._get_recommendations(summary, categories)
        for rec in recommendations:
            report.append(f"• {rec}")

        report.append("")
        report.append("=" * 80)

        return "\n".join(report)

    def _get_summary(self) -> Dict[str, Any]:
        """Calculate overall test summary."""
        tests = self.results.get("tests", [])
        if not tests:
            return {
                "total": 0, "passed": 0, "failed": 0, "skipped": 0,
                "errors": 0, "pass_rate": 0.0, "duration": 0.0
            }

        total = len(tests)
        passed = sum(1 for t in tests if t.get("outcome") == "passed")
        failed = sum(1 for t in tests if t.get("outcome") == "failed")
        skipped = sum(1 for t in tests if t.get("outcome") == "skipped")
        errors = sum(1 for t in tests if t.get("outcome") == "error")

        duration = sum(t.get("duration", 0) for t in tests)
        pass_rate = (passed / total * 100) if total > 0 else 0

        return {
            "total": total,
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "errors": errors,
            "pass_rate": pass_rate,
            "duration": duration,
        }

    def _get_category_breakdown(self) -> Dict[str, Dict]:
        """Break down results by test category."""
        tests = self.results.get("tests", [])
        categories = {
            "Single-Source Queries": [],
            "Cross-Source Queries": [],
            "Complex SQL Patterns": [],
            "Validation Checkpoints": [],
            "Enhancement Features": [],
            "Routing Paths": [],
            "Error Recovery": [],
            "Performance Metrics": [],
            "End-to-End Scenarios": [],
        }

        # Classify tests by name pattern
        for test in tests:
            name = test.get("nodeid", "")

            if "TestSingleSourceQueries" in name:
                categories["Single-Source Queries"].append(test)
            elif "TestCrossSourceQueries" in name:
                categories["Cross-Source Queries"].append(test)
            elif "TestComplexSQLPatterns" in name:
                categories["Complex SQL Patterns"].append(test)
            elif "TestValidationCheckpoints" in name:
                categories["Validation Checkpoints"].append(test)
            elif "TestEnhancements" in name:
                categories["Enhancement Features"].append(test)
            elif "TestRoutingPaths" in name:
                categories["Routing Paths"].append(test)
            elif "TestErrorRecoveryAndRetry" in name:
                categories["Error Recovery"].append(test)
            elif "TestPerformanceMetrics" in name:
                categories["Performance Metrics"].append(test)
            elif "TestEndToEndScenario" in name:
                categories["End-to-End Scenarios"].append(test)

        # Calculate stats per category
        stats = {}
        for cat, test_list in categories.items():
            if not test_list:
                continue

            total = len(test_list)
            passed = sum(1 for t in test_list if t.get("outcome") == "passed")
            failed = total - passed
            avg_duration = sum(t.get("duration", 0) for t in test_list) / total if total > 0 else 0

            stats[cat] = {
                "total": total,
                "passed": passed,
                "failed": failed,
                "avg_duration": avg_duration,
            }

        return stats

    def _get_feature_coverage(self) -> Dict[str, bool]:
        """Check which features have been tested."""
        tests = self.results.get("tests", [])
        test_names = " ".join([t.get("nodeid", "") for t in tests])

        coverage = {
            "CSV Data Source": "csv" in test_names.lower(),
            "SQLite Data Source": "sqlite" in test_names.lower(),
            "Cross-Source JOIN": "cross_source" in test_names.lower(),
            "Aggregation Queries": "aggregation" in test_names.lower(),
            "Window Functions": "window" in test_names.lower() or "cumulative" in test_names.lower(),
            "Date Filtering": "date" in test_names.lower() or "2024" in test_names.lower(),
            "Top-N Queries": "top_n" in test_names.lower(),
            "Validation Checkpoint 2 (LIMIT)": "checkpoint_2" in test_names.lower(),
            "Validation Checkpoint 4 (English)": "checkpoint_4" in test_names.lower(),
            "Validation Checkpoint 6 (Empty Result)": "checkpoint_6" in test_names.lower(),
            "Validation Checkpoint 7 (Alignment)": "checkpoint_7" in test_names.lower(),
            "Enhancement 3 (JOIN Hints)": "enhancement_3" in test_names.lower(),
            "Enhancement 4 (SQL Patterns)": "enhancement_4" in test_names.lower(),
            "Enhancement 5 (Routing Feedback)": "enhancement_5" in test_names.lower(),
            "FAST Routing Path": "fast_path" in test_names.lower(),
            "STANDARD Routing Path": "standard_path" in test_names.lower(),
            "FULL Routing Path": "full_path" in test_names.lower(),
            "Error Recovery": "error_recovery" in test_names.lower() or "table_not_found" in test_names.lower(),
            "Multi-Turn Context": "conversation_context" in test_names.lower() or "context_carryover" in test_names.lower(),
        }

        return coverage

    def _get_failed_tests(self) -> List[Dict]:
        """Extract details of failed tests."""
        tests = self.results.get("tests", [])
        failed = []

        for test in tests:
            if test.get("outcome") == "failed":
                failed.append({
                    "name": test.get("nodeid", "").split("::")[-1],
                    "error": test.get("call", {}).get("longrepr", "Unknown error"),
                    "duration": test.get("duration", 0),
                })

        return failed

    def _get_performance_metrics(self) -> Dict:
        """Calculate performance metrics."""
        tests = self.results.get("tests", [])
        durations = [t.get("duration", 0) for t in tests if t.get("outcome") == "passed"]

        if not durations:
            return {
                "fastest": {"name": "N/A", "duration": 0},
                "slowest": {"name": "N/A", "duration": 0},
                "median": 0,
            }

        durations_sorted = sorted(durations)
        median = durations_sorted[len(durations_sorted) // 2]

        fastest_idx = durations.index(min(durations))
        slowest_idx = durations.index(max(durations))

        passed_tests = [t for t in tests if t.get("outcome") == "passed"]

        return {
            "fastest": {
                "name": passed_tests[fastest_idx].get("nodeid", "").split("::")[-1],
                "duration": durations[fastest_idx],
            },
            "slowest": {
                "name": passed_tests[slowest_idx].get("nodeid", "").split("::")[-1],
                "duration": durations[slowest_idx],
            },
            "median": median,
        }

    def _get_recommendations(self, summary: Dict, categories: Dict) -> List[str]:
        """Generate actionable recommendations based on results."""
        recommendations = []

        # Check pass rate
        if summary["pass_rate"] < 80:
            recommendations.append(
                f"⚠ Pass rate is {summary['pass_rate']:.1f}% - investigate failed tests immediately"
            )
        elif summary["pass_rate"] >= 95:
            recommendations.append(
                "✓ Excellent pass rate - system is stable"
            )

        # Check category failures
        for cat, stats in categories.items():
            if stats["failed"] > 0:
                recommendations.append(
                    f"⚠ {cat}: {stats['failed']} failure(s) - needs attention"
                )

        # Check performance
        if summary["duration"] > 120:
            recommendations.append(
                f"⚡ Total test duration ({summary['duration']:.1f}s) is high - consider optimization"
            )

        # Check coverage gaps
        if not any("Cross-Source" in cat for cat in categories.keys()):
            recommendations.append(
                "📌 Add more cross-source query tests for better coverage"
            )

        if not recommendations:
            recommendations.append("✓ All metrics look good - no action needed")

        return recommendations


def run_comprehensive_tests(
    test_file: str = "backend/tests/test_comprehensive_multisource.py",
    output_dir: str = "test_reports",
) -> bool:
    """
    Run comprehensive test suite and generate reports.

    Returns:
        bool: True if all tests passed, False otherwise
    """
    print("=" * 80)
    print("  RUNNING COMPREHENSIVE MULTI-SOURCE TEST SUITE")
    print("=" * 80)
    print()

    # Create output directory
    output_path = Path(output_dir)
    output_path.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_report = output_path / f"test_results_{timestamp}.json"
    html_report = output_path / f"test_report_{timestamp}.html"
    text_report = output_path / f"test_summary_{timestamp}.txt"

    # Run pytest with JSON report
    print(f"📝 Executing tests from: {test_file}")
    print(f"📊 JSON report will be saved to: {json_report}")
    print()

    start_time = time.time()

    cmd = [
        sys.executable,
        "-m",
        "pytest",
        test_file,
        "-v",
        "--tb=short",
        "--json-report",
        f"--json-report-file={json_report}",
        "--html=" + str(html_report),
        "--self-contained-html",
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,  # 5 minute timeout
        )

        elapsed = time.time() - start_time
        print()
        print(f"⏱ Test execution completed in {elapsed:.2f}s")
        print()

        # Always print stdout (test output)
        if result.stdout:
            print(result.stdout)
        # When failed or no output, print stderr (e.g. import errors, plugin missing)
        if result.stderr:
            print("STDERR:", result.stderr)

        # Analyze results
        if json_report.exists():
            analyzer = TestResultAnalyzer(str(json_report))
            report_text = analyzer.generate_report()

            # Save text report
            with open(text_report, 'w', encoding='utf-8') as f:
                f.write(report_text)

            # Print to console
            print()
            print(report_text)
            print()
            print(f"✓ Detailed report saved to: {text_report}")
            print(f"✓ HTML report saved to: {html_report}")
            print(f"✓ JSON data saved to: {json_report}")
        else:
            print("⚠ No JSON report generated.")
            print("  Possible causes: pytest-json-report not installed, or pytest failed at collection.")
            print("  Install: pip install pytest-json-report pytest-html")
            print("  Run pytest directly to see errors: pytest", test_file, "-v")

        # Return success status
        return result.returncode == 0

    except subprocess.TimeoutExpired:
        print("❌ Test execution timed out after 5 minutes")
        return False
    except Exception as e:
        print(f"❌ Error running tests: {e}")
        return False


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Run comprehensive multi-source SQL agent tests"
    )
    parser.add_argument(
        "--test-file",
        default="backend/tests/test_comprehensive_multisource.py",
        help="Path to test file",
    )
    parser.add_argument(
        "--output-dir",
        default="test_reports",
        help="Directory for test reports",
    )

    args = parser.parse_args()

    success = run_comprehensive_tests(
        test_file=args.test_file,
        output_dir=args.output_dir,
    )

    sys.exit(0 if success else 1)

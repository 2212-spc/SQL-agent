"""
A/B evaluation runner for the agent's end-to-end "智能取数" quality.

This script runs the same pytest suite twice with different env toggles:
- A_ON:  enable low-cost, deterministic hint modules (terminology/few-shot/pattern/join hints)
- A_OFF: disable those hints to measure their contribution

It does NOT print or require API keys. You must export DF_API_URL/DF_API_KEY (or OPENAI_*)
in your shell before running.

Usage (PowerShell, from backend/):
  python tests/run_ab_eval.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple, List


def _suite() -> List[str]:
    """
    Choose an eval suite.

    Default is a short A/B-sensitive suite that is intentionally designed to
    produce measurable deltas between A_ON and A_OFF.

    Set `AB_EVAL_SUITE=comprehensive` to run the full comprehensive suite.
    """
    name = (os.getenv("AB_EVAL_SUITE") or "sensitive").strip().lower()
    if name in {"comprehensive", "full"}:
        return ["-q", "-m", "requires_openai", "tests/test_comprehensive_multisource.py"]
    if name in {"sensitive", "ab_sensitive"}:
        return ["-q", "-m", "requires_openai", "tests/test_ab_sensitive_evalset.py"]
    # Allow custom overrides (space-separated pytest args).
    custom = os.getenv("AB_EVAL_CUSTOM_ARGS", "").strip()
    if custom:
        return custom.split()
    return ["-q", "-m", "requires_openai", "tests/test_ab_sensitive_evalset.py"]


@dataclass
class RunResult:
    name: str
    rc: int
    duration_s: float
    summary: str
    passed: Optional[int]
    failed: Optional[int]
    skipped: Optional[int]


def _parse_summary(output: str) -> Tuple[Optional[int], Optional[int], Optional[int], str]:
    """
    Parse pytest summary like:
      "13 failed, 10 passed, 1 deselected, 48 warnings in 98.67s"
      "24 passed, 3 skipped in 4.15s"
    """
    lines = [l.strip() for l in (output or "").splitlines() if l.strip()]
    summary = ""
    for l in reversed(lines):
        if " in " in l and ("passed" in l or "failed" in l or "skipped" in l):
            summary = l
            break
    if not summary:
        return None, None, None, ""

    def _num(pattern: str) -> Optional[int]:
        m = re.search(pattern, summary)
        return int(m.group(1)) if m else None

    passed = _num(r"(\d+)\s+passed")
    failed = _num(r"(\d+)\s+failed")
    skipped = _num(r"(\d+)\s+skipped")
    return passed, failed, skipped, summary


def _detect_blocker(output: str) -> str:
    text = output or ""
    if "openai.AuthenticationError" in text or "AuthenticationError" in text:
        if "401" in text or "无效的令牌" in text:
            return "LLM_AUTH_401"
        return "LLM_AUTH_ERROR"
    if "402" in text:
        return "LLM_PAYMENT_402"
    if "Rate limit" in text or "429" in text:
        return "LLM_RATE_LIMIT"
    return ""


def _run_once(name: str, env_overrides: Dict[str, str]) -> RunResult:
    env = os.environ.copy()
    env.update(env_overrides)

    start = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *_suite()],
        env=env,
        capture_output=True,
        text=True,
    )
    duration_s = time.time() - start

    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    passed, failed, skipped, summary = _parse_summary(output)
    blocker = _detect_blocker(output)
    if blocker and not summary:
        summary = f"(blocked: {blocker})"

    # Keep a compact summary; write full logs to disk.
    log_dir = Path("tests") / ".ab_eval_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / f"{name}.stdout.txt").write_text(proc.stdout or "", encoding="utf-8", errors="ignore")
    (log_dir / f"{name}.stderr.txt").write_text(proc.stderr or "", encoding="utf-8", errors="ignore")
    (log_dir / f"{name}.blocker.txt").write_text(blocker or "", encoding="utf-8", errors="ignore")

    return RunResult(
        name=name,
        rc=proc.returncode,
        duration_s=duration_s,
        summary=summary,
        passed=passed,
        failed=failed,
        skipped=skipped,
    )


def main() -> int:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    suite = _suite()

    # A: keep the "deterministic hints" on (terminology/few-shot/pattern/join hints).
    a_on = {
        # Freeze learning for reproducibility in benchmark-style eval.
        "SQLBOT_FREEZE_LEARNING": "1",
        "RAG_ENABLE_TERMINOLOGY": "1",
        "RAG_ENABLE_FEW_SHOT": "1",
        "RAG_ENABLE_SCHEMA_RELATIONSHIP_HINTS": "1",
        "RAG_ENABLE_SQL_PATTERN_HINTS": "1",
        # Keep other expensive/unstable improvements off for clean attribution.
        "RAG_ENABLE_QUERY_REWRITE": "0",
        "RAG_ENABLE_VALUE_RETRIEVER": "0",
        "RAG_ENABLE_ANALYSIS_COT": "0",
        "RAG_ENABLE_VECTOR_TERMINOLOGY": "0",
        "RAG_ENABLE_VECTOR_FEW_SHOT": "0",
        "SCHEMA_ENABLE_SEMANTIC_FILTERING": "0",
        "SCHEMA_ENABLE_VALUE_LINKING": "0",
    }

    # Baseline: disable hints entirely (still uses schema tool + SQL generation).
    a_off = {
        "SQLBOT_FREEZE_LEARNING": "1",
        "RAG_ENABLE_TERMINOLOGY": "0",
        "RAG_ENABLE_FEW_SHOT": "0",
        "RAG_ENABLE_SCHEMA_RELATIONSHIP_HINTS": "0",
        "RAG_ENABLE_SQL_PATTERN_HINTS": "0",
        "RAG_ENABLE_QUERY_REWRITE": "0",
        "RAG_ENABLE_VALUE_RETRIEVER": "0",
        "RAG_ENABLE_ANALYSIS_COT": "0",
        "RAG_ENABLE_VECTOR_TERMINOLOGY": "0",
        "RAG_ENABLE_VECTOR_FEW_SHOT": "0",
        "SCHEMA_ENABLE_SEMANTIC_FILTERING": "0",
        "SCHEMA_ENABLE_VALUE_LINKING": "0",
    }

    print(f"[AB-EVAL] {timestamp}")
    print("[AB-EVAL] Suite:", " ".join(suite))

    r_on = _run_once("A_ON", a_on)
    print(f"[AB-EVAL] A_ON  rc={r_on.rc}  {r_on.summary or '(no summary)'}  time={r_on.duration_s:.1f}s")

    r_off = _run_once("A_OFF", a_off)
    print(f"[AB-EVAL] A_OFF rc={r_off.rc} {r_off.summary or '(no summary)'}  time={r_off.duration_s:.1f}s")

    report = Path("tests") / f"AB_EVAL_REPORT_{datetime.now().strftime('%Y-%m-%d')}.md"
    delta_passed = (r_on.passed or 0) - (r_off.passed or 0) if (r_on.passed is not None and r_off.passed is not None) else None
    delta_failed = (r_on.failed or 0) - (r_off.failed or 0) if (r_on.failed is not None and r_off.failed is not None) else None

    report.write_text(
        "\n".join(
            [
                f"# A/B E2E Eval Report ({timestamp})",
                "",
                "Suite:",
                f"- `{' '.join(suite)}`",
                "",
                "## Results",
                f"- A_ON:  rc={r_on.rc}, passed={r_on.passed}, failed={r_on.failed}, skipped={r_on.skipped}",
                f"  - summary: `{r_on.summary}`",
                f"  - duration_s: {r_on.duration_s:.2f}",
                f"- A_OFF: rc={r_off.rc}, passed={r_off.passed}, failed={r_off.failed}, skipped={r_off.skipped}",
                f"  - summary: `{r_off.summary}`",
                f"  - duration_s: {r_off.duration_s:.2f}",
                "",
                "## Deltas (A_ON - A_OFF)",
                f"- passed_delta: {delta_passed}",
                f"- failed_delta: {delta_failed}",
                f"- duration_s_delta: {((r_on.duration_s - r_off.duration_s) if (r_on.duration_s and r_off.duration_s) else None):.2f}",
                "",
                "## Logs",
                "- `tests/.ab_eval_logs/A_ON.stdout.txt`",
                "- `tests/.ab_eval_logs/A_ON.stderr.txt`",
                "- `tests/.ab_eval_logs/A_OFF.stdout.txt`",
                "- `tests/.ab_eval_logs/A_OFF.stderr.txt`",
                "",
            ]
        ),
        encoding="utf-8",
    )

    print(f"[AB-EVAL] Report written: {report}")
    # Return non-zero if A_ON run failed completely.
    return 0 if r_on.rc == 0 else r_on.rc


if __name__ == "__main__":
    raise SystemExit(main())

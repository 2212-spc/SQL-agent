"""
Phase 3 Verification Tests - Prompt restructuring + ErrorClassifier

Tests:
1. Import validation for new/modified modules
2. Prompt builder XML structure tests
3. Path-based trimming tests (FAST/STANDARD/FULL)
4. ErrorClassifier classification tests
5. Correction prompt generation tests
6. Backward compatibility (generation.py integration)
"""
import sys
import os

# Set required env vars before any imports
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("SECRET_KEY", "test-secret")

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

passed = 0
failed = 0


def check(name, condition, detail=""):
    """Helper to avoid pytest collecting this as a test (pytest collects test*)."""
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS: {name}")
    else:
        failed += 1
        print(f"  FAIL: {name} {detail}")


# ===== 1. Import Validation =====
print("\n=== 1. Import Validation ===")

try:
    from backend.agents.prompts.builder import build_system_prompt, PATH_FAST, PATH_STANDARD, PATH_FULL
    check("Import builder", True)
except Exception as e:
    check("Import builder", False, str(e))

try:
    from backend.agents.prompts.error_classifier import classify_error, ErrorType, ClassifiedError
    check("Import error_classifier", True)
except Exception as e:
    check("Import error_classifier", False, str(e))

try:
    from backend.agents.prompts.correction import build_correction_prompt
    check("Import correction", True)
except Exception as e:
    check("Import correction", False, str(e))


# ===== 2. Prompt Builder - XML Structure =====
print("\n=== 2. Prompt Builder - XML Structure ===")

prompt_standard = build_system_prompt(datasource_id=1)

check("Contains <ROLE> tag", "<ROLE>" in prompt_standard and "</ROLE>" in prompt_standard)
check("Contains <DATASOURCE> tag", "<DATASOURCE>" in prompt_standard and "</DATASOURCE>" in prompt_standard)
check("Contains <SAFETY> tag", "<SAFETY>" in prompt_standard and "</SAFETY>" in prompt_standard)
check("Contains <WORKFLOW> tag", "<WORKFLOW>" in prompt_standard and "</WORKFLOW>" in prompt_standard)
check("Contains <RULES> tag", "<RULES>" in prompt_standard and "</RULES>" in prompt_standard)
check("Contains datasource_id=1", "datasource_id=1" in prompt_standard)
check("No old-style 【禁止】 tag", "【禁止】" not in prompt_standard)


# ===== 3. Path-Based Trimming =====
print("\n=== 3. Path-Based Trimming ===")

sql_rules = {
    "critical_rules": "LIMIT rule test",
    "column_name_rules": "Column rule test",
    "select_only_required_columns": "Select rule test",
    "where_clause_rules": "WHERE rule test",
    "process_validation": "Validation rule test",
}

rag_context = {
    "related_terms": ["term1: definition1", "term2: definition2"],
    "similar_examples": [{"question": "q1", "sql": "SELECT 1"}],
    "value_linking": [{"table_name": "t1", "column_name": "c1", "value": "v1"}],
    "query_thinking": "thinking text",
    "analysis_plan": {
        "thinking": "plan thinking",
        "steps": [{"action": "a1", "reason": "r1", "table_name": "t1", "columns": "c1"}],
        "summary_intent": "intent",
    },
}

prompt_fast = build_system_prompt(
    datasource_id=1,
    rag_context=rag_context,
    sql_rules=sql_rules,
    routing_path=PATH_FAST,
)

prompt_std = build_system_prompt(
    datasource_id=1,
    rag_context=rag_context,
    sql_rules=sql_rules,
    routing_path=PATH_STANDARD,
)

prompt_full = build_system_prompt(
    datasource_id=1,
    rag_context=rag_context,
    sql_rules=sql_rules,
    routing_path=PATH_FULL,
)

# FAST should be shortest
check("FAST shorter than STANDARD", len(prompt_fast) < len(prompt_std),
     f"FAST={len(prompt_fast)}, STD={len(prompt_std)}")
check("STANDARD shorter than FULL", len(prompt_std) < len(prompt_full),
     f"STD={len(prompt_std)}, FULL={len(prompt_full)}")

# FAST: no TERMINOLOGY, EXAMPLES, VALUE_LINKING, ANALYSIS
check("FAST: no TERMINOLOGY", "<TERMINOLOGY>" not in prompt_fast)
check("FAST: no EXAMPLES", "<EXAMPLES>" not in prompt_fast)
check("FAST: no VALUE_LINKING", "<VALUE_LINKING>" not in prompt_fast)
check("FAST: no ANALYSIS", "<ANALYSIS>" not in prompt_fast)
check("FAST: no WHERE rules", "WHERE rule test" not in prompt_fast)
check("FAST: has critical rules", "LIMIT rule test" in prompt_fast)

# STANDARD: has TERMINOLOGY + EXAMPLES, no VALUE_LINKING/ANALYSIS
check("STANDARD: has TERMINOLOGY", "<TERMINOLOGY>" in prompt_std)
check("STANDARD: has EXAMPLES", "<EXAMPLES>" in prompt_std)
check("STANDARD: no VALUE_LINKING", "<VALUE_LINKING>" not in prompt_std)
check("STANDARD: no ANALYSIS", "<ANALYSIS>" not in prompt_std)
check("STANDARD: has WHERE rules", "WHERE rule test" in prompt_std)

# FULL: has everything
check("FULL: has TERMINOLOGY", "<TERMINOLOGY>" in prompt_full)
check("FULL: has EXAMPLES", "<EXAMPLES>" in prompt_full)
check("FULL: has VALUE_LINKING", "<VALUE_LINKING>" in prompt_full)
check("FULL: has ANALYSIS", "<ANALYSIS>" in prompt_full)
check("FULL: has analysis plan", "intent" in prompt_full)

# Cross-source
prompt_cross = build_system_prompt(
    datasource_id=1,
    cross_source_mode=True,
    routing_path=PATH_STANDARD,
)
check("Cross-source: has CROSS_SOURCE tag", "<CROSS_SOURCE>" in prompt_cross)
check("Cross-source: mentions DuckDB", "DuckDB" in prompt_cross)


# ===== 4. ErrorClassifier Tests =====
print("\n=== 4. ErrorClassifier Tests ===")

# Table not found
result = classify_error("Catalog Error: Table 'orders' not found")
check("Classify: table not found", result.error_type == ErrorType.TABLE_NOT_FOUND)
check("Extract: table name 'orders'", result.extracted_entity is not None)

result2 = classify_error("relation users does not exist")
check("Classify: relation not exist", result2.error_type == ErrorType.TABLE_NOT_FOUND)

# Column not found
result3 = classify_error("Binder Error: Referenced column 'price' not found")
check("Classify: column not found (Binder)", result3.error_type == ErrorType.COLUMN_NOT_FOUND)

result4 = classify_error("column 'total_sales' does not exist")
check("Classify: column not exist", result4.error_type == ErrorType.COLUMN_NOT_FOUND)

# GROUP BY
result5 = classify_error("column must appear in the GROUP BY clause")
check("Classify: group by error", result5.error_type == ErrorType.GROUP_BY_ERROR)

# Type mismatch
result6 = classify_error("Conversion Error: could not convert string to int")
check("Classify: type mismatch", result6.error_type == ErrorType.TYPE_MISMATCH)

# Syntax error
result7 = classify_error("Parser Error: syntax error at or near 'SELCT'")
check("Classify: syntax error", result7.error_type == ErrorType.SYNTAX_ERROR)

# Ambiguous column
result8 = classify_error("column reference 'id' is ambiguous")
check("Classify: ambiguous column", result8.error_type == ErrorType.AMBIGUOUS_COLUMN)

# Timeout
result9 = classify_error("query timed out after 30 seconds")
check("Classify: timeout", result9.error_type == ErrorType.TIMEOUT)

# Unknown
result10 = classify_error("some random error that doesn't match patterns")
check("Classify: unknown fallback", result10.error_type == ErrorType.UNKNOWN)


# ===== 5. Correction Prompt Tests =====
print("\n=== 5. Correction Prompt Tests ===")

# Table not found → should suggest re-fetching schema
corr1 = build_correction_prompt(
    datasource_id=1,
    failed_sql="SELECT * FROM orders",
    error_message="Catalog Error: Table 'orders' not found"
)
check("Correction: has XML structure", "<CORRECTION>" in corr1 and "</CORRECTION>" in corr1)
check("Correction: has ERROR_INFO", "<ERROR_INFO>" in corr1)
check("Correction: has FAILED_SQL", "<FAILED_SQL>" in corr1)
check("Correction: has FIX_STRATEGY", "<FIX_STRATEGY>" in corr1)
check("Correction: table_not_found → re-fetch schema",
     "get_datasource_schema" in corr1)
check("Correction: has datasource_id", "datasource_id=1" in corr1)

# Syntax error → direct fix
corr2 = build_correction_prompt(
    datasource_id=2,
    failed_sql="SELCT * FROM users",
    error_message="Parser Error: syntax error at or near 'SELCT'"
)
check("Correction: syntax → no schema re-fetch",
     "get_datasource_schema" not in corr2)
check("Correction: syntax → mentions SQL keywords",
     "SELECT" in corr2)

# GROUP BY error
corr3 = build_correction_prompt(
    datasource_id=1,
    failed_sql="SELECT city, SUM(amount) FROM sales",
    error_message="column 'city' must appear in the GROUP BY clause"
)
check("Correction: group_by → mentions GROUP BY fix",
     "GROUP BY" in corr3)


# ===== 6. Backward Compatibility =====
print("\n=== 6. Backward Compatibility ===")

# Default routing_path should work
prompt_default = build_system_prompt(datasource_id=5)
check("Default prompt works without routing_path", len(prompt_default) > 100)
check("Default prompt has 6-step workflow", "步骤1" in prompt_default)

# Empty rag_context and sql_rules
prompt_minimal = build_system_prompt(
    datasource_id=1,
    rag_context={},
    sql_rules={},
    routing_path=PATH_FAST,
)
check("Minimal FAST prompt works", len(prompt_minimal) > 50)
check("Minimal: no TERMINOLOGY", "<TERMINOLOGY>" not in prompt_minimal)
check("Minimal: no EXAMPLES", "<EXAMPLES>" not in prompt_minimal)


# ===== Summary =====
print(f"\n{'='*50}")
print(f"Phase 3 Results: {passed} passed, {failed} failed out of {passed + failed}")
print(f"{'='*50}")


def test_phase3_all_checks_passed():
    """Pytest entry: all checks run at import time; assert none failed."""
    assert failed == 0, f"Phase 3: {failed} check(s) failed (see output above)"

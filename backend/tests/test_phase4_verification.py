"""
Phase 4 Verification Tests

Tests:
1. Import validation (all new/modified modules)
2. RAG degradation strategy (4.1)
3. Excel export utility (4.2)
4. Export config validation (4.2)
5. CORS config (4.3)
6. ChatRecord type fix (4.3)
7. Regression: Phase 3 modules still work
"""
import sys
import os
import pytest

# This verification module imports FastAPI routers/helpers. In minimal test envs
# FastAPI may be absent; skip the whole module in that case.
pytest.importorskip("fastapi")

os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("SECRET_KEY", "test-secret")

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
    from backend.agents.pipeline.nodes.retrieval import (
        retrieve_knowledge_node, _retrieve_terminology, _retrieve_examples, _FALLBACK_EXAMPLES
    )
    check("Import retrieval node (4.1)", True)
except Exception as e:
    check("Import retrieval node (4.1)", False, str(e))

try:
    from backend.utils.excel_export import (
        ExcelExportConfig, export_to_excel, is_excel_export_available
    )
    check("Import excel_export (4.2)", True)
except Exception as e:
    check("Import excel_export (4.2)", False, str(e))

try:
    from backend.agents.prompts.error_classifier import classify_error, ErrorType
    check("Import error_classifier (Phase 3 regression)", True)
except Exception as e:
    check("Import error_classifier (Phase 3 regression)", False, str(e))

try:
    from backend.agents.prompts.builder import build_system_prompt, PATH_FAST, PATH_STANDARD, PATH_FULL
    check("Import prompt builder (Phase 3 regression)", True)
except Exception as e:
    check("Import prompt builder (Phase 3 regression)", False, str(e))

try:
    from backend.agents.prompts.correction import build_correction_prompt
    check("Import correction (Phase 3 regression)", True)
except Exception as e:
    check("Import correction (Phase 3 regression)", False, str(e))


# ===== 2. RAG Degradation (4.1) =====
print("\n=== 2. RAG Degradation (4.1) ===")

check("Fallback examples exist", len(_FALLBACK_EXAMPLES) >= 2)
check("Fallback has question field", "question" in _FALLBACK_EXAMPLES[0])
check("Fallback has sql field", "sql" in _FALLBACK_EXAMPLES[0])

# Test _retrieve_examples with a mock that raises
class MockFewShotFailing:
    def retrieve(self, *a, **kw):
        raise RuntimeError("vector store down")

fallback_result = _retrieve_examples(MockFewShotFailing(), "test query", None)
check("Few-shot fallback on failure", fallback_result == _FALLBACK_EXAMPLES)

# Test _retrieve_examples with a mock that returns empty
class MockFewShotEmpty:
    def retrieve(self, *a, **kw):
        return []

empty_result = _retrieve_examples(MockFewShotEmpty(), "test query", None)
check("Few-shot fallback on empty", empty_result == _FALLBACK_EXAMPLES)

# Test _retrieve_examples with a mock that returns data
class MockFewShotOK:
    def retrieve(self, *a, **kw):
        return [{"question": "real", "sql": "SELECT 1"}]

ok_result = _retrieve_examples(MockFewShotOK(), "test query", None)
check("Few-shot uses real data when available", ok_result == [{"question": "real", "sql": "SELECT 1"}])

# Test _retrieve_terminology with a mock that partially fails
class MockTerminology:
    def extract_terms(self, query, ds_id):
        from dataclasses import dataclass, field as dfield
        from typing import Optional, Dict, List
        @dataclass
        class FakeTerm:
            term: str
            definition: str
            sql_expression: Optional[str] = None
        return [("sales", FakeTerm(term="sales", definition="total revenue"))]

    def retrieve(self, *a, **kw):
        raise RuntimeError("vector store down")

term_result = _retrieve_terminology(MockTerminology(), "sales query", None)
check("Terminology degraded: exact-match works", len(term_result) >= 1)
check("Terminology degraded: contains sales", any("sales" in t for t in term_result))


# ===== 3. Excel Export (4.2) =====
print("\n=== 3. Excel Export (4.2) ===")

check("is_excel_export_available returns bool", isinstance(is_excel_export_available(), bool))

# Test with sample data (will fail gracefully if no engine)
sample_data = [
    {"name": "Alice", "age": 30, "city": "Beijing"},
    {"name": "Bob", "age": 25, "city": "Shanghai"},
]
content, result = export_to_excel(sample_data)
if is_excel_export_available():
    check("Excel export succeeds", result.success)
    check("Excel content not empty", len(content) > 0)
    check("Excel row count", result.row_count == 2)
    check("Excel column count", result.column_count == 3)
else:
    check("Excel export reports unavailable", not result.success)
    check("Excel error mentions openpyxl", "openpyxl" in (result.error_message or ""))

# Test with empty data
content_empty, result_empty = export_to_excel([])
check("Excel empty data handled", not result_empty.success)

# Test ExcelExportConfig
config = ExcelExportConfig(sheet_name="TestSheet", max_rows=5)
check("ExcelExportConfig sheet_name", config.sheet_name == "TestSheet")
check("ExcelExportConfig max_rows", config.max_rows == 5)

# Test max_rows truncation
big_data = [{"x": i} for i in range(10)]
_, result_truncated = export_to_excel(big_data, config=ExcelExportConfig(max_rows=5))
if is_excel_export_available():
    check("Excel max_rows truncation", result_truncated.row_count == 5)
else:
    check("Excel max_rows (no engine)", True)  # Skip


# ===== 4. Export Config Validation (4.2) =====
print("\n=== 4. Export Config Validation (4.2) ===")

# Config validation now raises HTTPException for invalid encoding
from backend.api.export import _build_csv_config, ExportConfigRequest
from fastapi import HTTPException

# Valid config should work
valid_req = ExportConfigRequest(encoding="utf-8-sig", delimiter=",")
config = _build_csv_config(valid_req)
check("Valid config builds OK", config is not None)

# Invalid encoding should raise HTTPException
try:
    invalid_req = ExportConfigRequest(encoding="invalid-encoding")
    _build_csv_config(invalid_req)
    check("Invalid encoding raises error", False, "No exception raised")
except HTTPException as e:
    check("Invalid encoding raises HTTPException", e.status_code == 400)
    check("Error message mentions encoding", "编码" in e.detail or "encoding" in e.detail.lower())
except Exception as e:
    check("Invalid encoding raises error", False, f"Wrong exception: {type(e).__name__}: {e}")


# ===== 5. CORS Config (4.3) =====
print("\n=== 5. CORS Config (4.3) ===")

from backend.core.config import Settings
# Check that CORS_ORIGINS field exists in Settings
check("Settings has CORS_ORIGINS", hasattr(Settings, 'model_fields') and 'CORS_ORIGINS' in Settings.model_fields)

# Check main.py uses config-driven CORS
import inspect
from backend import main as main_module
source = inspect.getsource(main_module)
check("main.py uses CORS_ORIGINS config", "CORS_ORIGINS" in source)
check("main.py no longer has allow_origins=['*']", 'allow_origins=["*"]' not in source)


# ===== 6. ChatRecord Type Fix (4.3) =====
print("\n=== 6. ChatRecord Type Fix (4.3) ===")

from backend.models.chat_models import ChatRecord
import inspect

sig = inspect.signature(ChatRecord.get_result_data)
return_annotation = sig.return_annotation
# Check the source has Union type
source_code = inspect.getsource(ChatRecord.get_result_data)
check("get_result_data mentions Union or list", "Union" in source_code or "list" in source_code)

sig2 = inspect.signature(ChatRecord.set_result_data)
source_code2 = inspect.getsource(ChatRecord.set_result_data)
check("set_result_data mentions Union or list", "Union" in source_code2 or "list" in source_code2)


# ===== 7. Phase 3 Regression =====
print("\n=== 7. Phase 3 Regression ===")

# Prompt builder
prompt = build_system_prompt(datasource_id=1, routing_path=PATH_FAST)
check("FAST prompt has ROLE", "<ROLE>" in prompt)
check("FAST prompt compact", "步骤1" not in prompt)

prompt_full = build_system_prompt(
    datasource_id=1,
    rag_context={"related_terms": ["term1"], "similar_examples": [{"question": "q", "sql": "s"}]},
    routing_path=PATH_FULL,
)
check("FULL prompt has TERMINOLOGY", "<TERMINOLOGY>" in prompt_full)
check("FULL prompt has EXAMPLES", "<EXAMPLES>" in prompt_full)

# Error classifier
result = classify_error("Catalog Error: Table 'orders' not found")
check("ErrorClassifier still works", result.error_type == ErrorType.TABLE_NOT_FOUND)

# Correction prompt
corr = build_correction_prompt(1, "SELECT * FROM bad_table", "Table not found")
check("Correction prompt still works", "<CORRECTION>" in corr)


# ===== Summary =====
print(f"\n{'='*50}")
print(f"Phase 4 Results: {passed} passed, {failed} failed out of {passed + failed}")
print(f"{'='*50}")


def test_phase4_all_checks_passed():
    """Pytest entry: all checks run at import time; assert none failed."""
    assert failed == 0, f"Phase 4: {failed} check(s) failed (see output above)"

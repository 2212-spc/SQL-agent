"""
A/B-sensitive evaluation suite.

Goal:
- Make the delta between A_ON and A_OFF observable.
- Cover the "RAG hint injection" design points (terminology / few-shot / join hints / pattern hints).
- Include at least one answer-correctness case where terminology is the differentiator.

Notes:
- These tests are meant to be run via `python tests/run_ab_eval.py` (marker: requires_openai).
- Some tests will naturally fail when specific RAG toggles are disabled (A_OFF), by design.
"""

from __future__ import annotations

from pathlib import Path
import csv

import pytest

pytest.importorskip("duckdb")

from backend.core.config import settings
from backend.agents.pipeline.config import PipelineConfig
from backend.agents.pipeline.nodes.retrieval import retrieve_knowledge_node
from backend.modules.rag.few_shot import few_shot_service
from backend.modules.rag.terminology import terminology_service
from backend.modules.rag.schema_relationships import schema_relationship_service
from backend.agents.sqlbot_agent import SQLBotAgent
from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
from backend.adapters.csv_datasource import CSVDataSource
from backend.agents.tools.datasource_manager import set_datasource_handler, clear_datasource_cache


def _config_from_settings() -> PipelineConfig:
    return PipelineConfig(
        llm=None,  # retrieval node doesn't need an LLM when column-ranker is off
        llm_with_tools=None,
        tools=[],
        sql_rules={},
        verbose=False,
        use_query_improvements=getattr(settings, "USE_QUERY_IMPROVEMENTS", True),
        rag_enable_terminology=getattr(settings, "RAG_ENABLE_TERMINOLOGY", True),
        rag_enable_few_shot=getattr(settings, "RAG_ENABLE_FEW_SHOT", True),
        rag_enable_query_rewrite=getattr(settings, "RAG_ENABLE_QUERY_REWRITE", False),
        rag_enable_value_retriever=getattr(settings, "RAG_ENABLE_VALUE_RETRIEVER", False),
        rag_enable_analysis_cot=getattr(settings, "RAG_ENABLE_ANALYSIS_COT", False),
        rag_enable_vector_terminology=getattr(settings, "RAG_ENABLE_VECTOR_TERMINOLOGY", False),
        rag_enable_vector_few_shot=getattr(settings, "RAG_ENABLE_VECTOR_FEW_SHOT", False),
        rag_enable_schema_relationship_hints=getattr(settings, "RAG_ENABLE_SCHEMA_RELATIONSHIP_HINTS", True),
        rag_enable_sql_pattern_hints=getattr(settings, "RAG_ENABLE_SQL_PATTERN_HINTS", True),
        rag_enable_column_ranker=False,
        schema_enable_semantic_filtering=False,
        schema_enable_value_linking=False,
    )


@pytest.fixture(autouse=True)
def _bootstrap_ab_assets():
    # Make few-shot deterministic and fast (lexical only).
    few_shot_service.vector_store = None

    # Ensure join-hints have something to return when enabled.
    schema_relationship_service.clear()
    schema_relationship_service.discover_from_schema(
        datasource_id=99,
        schema_info={
            "tables": [
                {"name": "orders", "columns": [{"name": "order_id"}, {"name": "customers_id"}, {"name": "m1"}]},
                {"name": "customers", "columns": [{"name": "id"}, {"name": "city"}]},
            ]
        },
    )

    # Provide at least one high-signal few-shot example.
    few_shot_service.add_example(
        question="AB_EVAL_EXAMPLE_TOKEN: 统计总金额",
        sql="SELECT SUM(m1) AS total_amount FROM orders LIMIT 1",
        description="AB eval: deterministic few-shot example for SUM(m1).",
        datasource_id=99,
        difficulty="easy",
    )
    yield


@pytest.mark.requires_openai
def test_ab_sensitive_injects_terminology():
    cfg = _config_from_settings()
    state = {"question": "AB_TERM: 统计GMV 同比", "datasource_id": 99}
    rag_context = retrieve_knowledge_node(state, cfg).get("rag_context") or {}

    assert "related_terms" in rag_context and rag_context["related_terms"], (
        "Expected terminology injection in A_ON; A_OFF should fail here by design."
    )


@pytest.mark.requires_openai
def test_ab_sensitive_injects_few_shot_examples():
    cfg = _config_from_settings()
    state = {"question": "AB_EVAL_EXAMPLE_TOKEN: 请统计总金额", "datasource_id": 99}
    rag_context = retrieve_knowledge_node(state, cfg).get("rag_context") or {}

    ex = rag_context.get("similar_examples") or []
    assert ex, "Expected few-shot injection in A_ON; A_OFF should fail here by design."
    assert any("AB_EVAL_EXAMPLE_TOKEN" in (e.get("question", "")) for e in ex)


@pytest.mark.requires_openai
def test_ab_sensitive_injects_join_hints():
    cfg = _config_from_settings()
    state = {
        "question": "AB_JOIN: 按城市统计订单总金额",
        "datasource_id": 99,
        # Provide a minimal schema_cache so the retrieval node can filter join hints by table names.
        "schema_cache": {
            "tables": [
                {"name": "orders", "columns": [{"name": "customers_id"}]},
                {"name": "customers", "columns": [{"name": "id"}]},
            ]
        },
    }
    rag_context = retrieve_knowledge_node(state, cfg).get("rag_context") or {}

    hints = rag_context.get("join_hints") or []
    assert hints, "Expected join-hints injection in A_ON; A_OFF should fail here by design."
    assert any("orders.customers_id" in h and "customers.id" in h for h in hints)


@pytest.mark.requires_openai
def test_ab_sensitive_injects_sql_pattern_hints():
    cfg = _config_from_settings()
    state = {"question": "AB_PATTERN: 对比2024年和2023年各月的销售额同比增长", "datasource_id": 99}
    rag_context = retrieve_knowledge_node(state, cfg).get("rag_context") or {}

    hints = rag_context.get("pattern_hints") or []
    assert hints, "Expected SQL pattern hints in A_ON; A_OFF should fail here by design."
    assert any("year_over_year" in h for h in hints)


def _write_ab_sales_csv(path: Path) -> Path:
    csv_file = path / "ab_sales.csv"
    rows = []
    for i in range(10):
        rows.append(
            {
                "m1": 10,          # true metric column (but name is meaningless)
                "gmv": 20,         # misleading column: looks like GMV but is wrong
                "order_date": f"2024-01-{i+1:02d}",
            }
        )
    with open(csv_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return csv_file


@pytest.fixture
def ab_sales_datasource(tmp_path: Path):
    csv_path = _write_ab_sales_csv(tmp_path)
    metadata = DataSourceMetadata(
        id=31,
        name="AB Sales CSV",
        type=DataSourceType.CSV,
        connection_config={"file_path": str(csv_path), "table_name": "ab_sales"},
    )
    ds = CSVDataSource(metadata)
    ds.connect()
    set_datasource_handler(31, ds)
    yield ds
    ds.disconnect()
    clear_datasource_cache()


@pytest.mark.asyncio
@pytest.mark.requires_openai
async def test_ab_sensitive_correctness_terminology_guides_metric_column(ab_sales_datasource):
    """
    A_ON expectation:
      - Terminology injects: GMV -> SUM(m1), so the agent should not sum the misleading `gmv` column.
    A_OFF expectation:
      - Without terminology, the agent is likely to sum `gmv` (wrong).
    """
    # Seed datasource-specific terminology for this eval case.
    terminology_service.add_term(
        term="GMV",
        definition="AB eval: For datasource 31, GMV must be computed from column m1 (NOT column gmv).",
        synonyms=["AB_GMV", "销售额", "营业额"],
        sql_expression="SUM(m1)",
        category="metric",
        datasource_id=31,
    )

    agent = SQLBotAgent(verbose=False)
    result = await agent.run(
        datasource_id=31,
        question="AB_GMV: 统计GMV总额",
        max_retries=1,
    )

    assert result["success"], result.get("error")
    qrd = result.get("query_result_data") or {}
    data = qrd.get("data") or []
    assert data and len(data[0]) >= 1

    # Expected: SUM(m1) = 10 rows * 10 = 100
    first_row = data[0]
    if isinstance(first_row, dict):
        cols = qrd.get("columns") or []
        if cols and cols[0] in first_row:
            value = first_row[cols[0]]
        else:
            value = next(iter(first_row.values()))
    else:
        value = first_row[0]
    assert float(value) == pytest.approx(100.0), f"Expected GMV=100 from m1; got {value} (likely summed gmv)."

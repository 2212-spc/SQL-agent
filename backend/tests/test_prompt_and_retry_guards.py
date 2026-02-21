from __future__ import annotations

from backend.agents.prompts.correction import build_correction_prompt
from backend.agents.pipeline.nodes.validation import validate_sql_aliases_node
from backend.agents.pipeline.nodes.finish import finish_node
from backend.agents.pipeline.config import PipelineConfig
from backend.modules.routing_feedback import routing_feedback_tracker


def test_correction_prompt_cross_source_mentions_cross_tools():
    prompt = build_correction_prompt(
        datasource_id=1,
        failed_sql="SELECT * FROM orders LIMIT 10",
        error_message='Catalog Error: Table with name orders does not exist! Did you mean "ds1_orders"?',
        cross_source_mode=True,
        selected_datasource_ids=[1, 2],
    )
    assert "get_cross_source_schema" in prompt
    assert "execute_cross_source_sql" in prompt
    assert "ds{datasource_id}_" in prompt or "ds1_orders" in prompt


def test_correction_prompt_single_source_mentions_execute_sql():
    prompt = build_correction_prompt(
        datasource_id=1,
        failed_sql="SELECT * FROM orders LIMIT 10",
        error_message="no such table: orders",
        cross_source_mode=False,
        selected_datasource_ids=None,
    )
    assert "execute_sql" in prompt
    assert "execute_cross_source_sql" not in prompt


def test_validation_attempts_increments_on_execution_error_without_result():
    cfg = PipelineConfig(llm=None, llm_with_tools=None, tools=[], verbose=False)
    state = {
        "messages": [],
        "last_sql": "SELECT 1 LIMIT 1",
        "query_result_data": None,
        "last_sql_error": "some execution error",
        "validation_attempts": 0,
    }
    update = validate_sql_aliases_node(state, cfg)
    assert update.get("validation_attempts") == 1


def test_finish_node_records_routing_feedback_even_when_eval_freezes_learning():
    routing_feedback_tracker.clear()
    cfg = PipelineConfig(llm=None, llm_with_tools=None, tools=[], verbose=False)
    state = {
        "messages": [{"role": "assistant", "content": "ok"}],
        "question": "统计总销售额",
        "routing_decision": {"path": "standard"},
        "query_result_data": {"columns": ["total_amount"], "data": [[1]], "row_count": 1, "sql": "SELECT 1 LIMIT 1"},
        "last_sql_error": None,
        "error_count": 0,
    }
    finish_node(state, cfg)
    stats = routing_feedback_tracker.get_stats("standard")
    assert stats["total"] > 0


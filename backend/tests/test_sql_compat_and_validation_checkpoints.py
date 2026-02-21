import json

import pytest


def test_convert_sql_for_duckdb_function_mappings():
    from backend.agents.tools.sql_tools import _convert_sql_for_duckdb

    sql = "SELECT DATE_FORMAT(order_date, '%Y-%m') AS ym, YEAR(order_date) AS y FROM t"
    converted = _convert_sql_for_duckdb(sql)
    assert "strftime" in converted.lower()
    assert "extract(year" in converted.lower()


def test_validation_checkpoints_limit_and_select_only():
    from backend.agents.pipeline.nodes.validation import (
        _validate_data_limit_checkpoint,
        _validate_sql_syntax_checkpoint,
    )

    ok, msg = _validate_data_limit_checkpoint("SELECT * FROM t LIMIT 10")
    assert ok is True
    assert msg == ""

    ok, msg = _validate_data_limit_checkpoint("SELECT * FROM t")
    assert ok is False
    assert "LIMIT" in msg

    ok, msg = _validate_sql_syntax_checkpoint("SELECT * FROM t")
    assert ok is True
    assert msg == ""

    ok, msg = _validate_sql_syntax_checkpoint("DELETE FROM t")
    assert ok is False
    assert "SELECT" in msg


def test_validation_result_quality_empty_result_triggers_retry_message():
    from backend.agents.pipeline.nodes.validation import _validate_result_quality

    ok, msg = _validate_result_quality(
        sql="SELECT * FROM t LIMIT 10",
        query_result_data={"row_count": 0, "data": [], "columns": ["a", "b"]},
    )
    assert ok is False
    assert msg.strip()


def test_validation_question_alignment_topn_requires_order_and_limit():
    from backend.agents.pipeline.nodes.validation import _validate_question_alignment

    ok, msg = _validate_question_alignment(
        sql="SELECT name, amount FROM sales LIMIT 10",
        question="请给我top 3 的客户",
    )
    assert ok is False
    assert "ORDER BY" in msg

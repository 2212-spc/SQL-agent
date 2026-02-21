import json
from dataclasses import dataclass
from typing import Any, List

import pytest

from langchain_core.messages import AIMessage


@pytest.fixture
def sqlite_ds():
    from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
    from backend.adapters.sql_datasource import SQLDataSource

    from sqlalchemy import create_engine, text, inspect, MetaData
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS orders"))
        conn.execute(text("""
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                city TEXT NOT NULL,
                amount REAL NOT NULL
            )
        """))
        conn.execute(
            text("INSERT INTO orders(id, city, amount) VALUES (1,'Beijing',120.0),(2,'Beijing',80.0),(3,'Shanghai',200.0),(4,'Guangzhou',50.0)")
        )

    metadata = DataSourceMetadata(
        id="sqlite_agent_graph",
        name="SQLite Agent Graph",
        type=DataSourceType.SQLITE,
        connection_config={"database_path": ":memory:"},
    )
    ds = SQLDataSource(metadata)
    ds.engine = engine
    ds._inspector = inspect(engine)
    ds._metadata_obj = MetaData()
    ds._connected = True
    yield ds
    ds.disconnect()


@dataclass
class _ScriptedLLM:
    """
    A minimal fake chat model that returns scripted AIMessage responses.

    It only implements `.invoke(messages)` which is what `agent_node` uses.
    """
    responses: List[AIMessage]
    calls: int = 0

    def invoke(self, messages: Any) -> AIMessage:
        if self.calls >= len(self.responses):
            return AIMessage(content="(no more scripted responses)")
        msg = self.responses[self.calls]
        self.calls += 1
        return msg


def _tool_call(name: str, args: dict, call_id: str) -> dict:
    # Keep this minimal; LangGraph ToolNode accepts the standard dict form.
    return {"name": name, "args": args, "id": call_id}


def test_graph_retries_when_validation_checkpoint_2_missing_limit(sqlite_ds, monkeypatch):
    """
    End-to-end (deterministic) graph run:
    - First SQL omits LIMIT (query still executes, but CP2 should reject it)
    - Agent retries with corrected SQL including LIMIT
    """
    from backend.agents.tools.datasource_manager import set_datasource_handler
    from backend.agents.tools.sql_tools import execute_sql
    from backend.agents.pipeline.config import PipelineConfig
    from backend.agents.pipeline.graph import build_graph
    from backend.agents.pipeline.state import build_initial_state

    set_datasource_handler(9001, sqlite_ds)

    llm = _ScriptedLLM(
        responses=[
            AIMessage(
                content="Run SQL (missing LIMIT).",
                tool_calls=[
                    _tool_call(
                        "execute_sql",
                        {"datasource_id": 9001, "sql": "SELECT city, SUM(amount) AS total_amount FROM orders GROUP BY city ORDER BY total_amount DESC", "limit": 1000},
                        "call_1",
                    )
                ],
            ),
            AIMessage(
                content="Retry with LIMIT.",
                tool_calls=[
                    _tool_call(
                        "execute_sql",
                        {"datasource_id": 9001, "sql": "SELECT city, SUM(amount) AS total_amount FROM orders GROUP BY city ORDER BY total_amount DESC LIMIT 10", "limit": 1000},
                        "call_2",
                    )
                ],
            ),
        ]
    )

    config = PipelineConfig(
        llm=llm,
        llm_with_tools=llm,
        tools=[execute_sql],
        verbose=False,
        use_query_improvements=True,
    )

    graph = build_graph(config).compile()

    # Force FAST routing to avoid importing/executing RAG components in this deterministic test.
    from backend.agents.router_agent import RoutingDecision, RoutingPath, QueryComplexity

    def _force_fast(_question: str, schema_summary=None, history_context=None):
        return RoutingDecision(
            path=RoutingPath.FAST,
            complexity=QueryComplexity.SIMPLE,
            confidence=0.99,
            reasoning="forced-fast-for-deterministic-test",
            skip_full_schema_retrieval=True,
            use_multi_candidate=False,
            max_retrieval_tables=0,
            need_clarification=False,
        )

    from backend.agents import router_agent as router_agent_module
    monkeypatch.setattr(router_agent_module.router_agent, "route", _force_fast)

    initial_state = build_initial_state(
        datasource_id=9001,
        question="查询各城市金额",
        max_retries=3,
    )
    final_state = graph.invoke(initial_state, {"recursion_limit": 50})

    assert final_state.get("query_result_data"), final_state.get("error") or final_state.get("last_sql_error")
    assert final_state.get("last_sql") and "LIMIT" in final_state["last_sql"].upper()
    assert final_state.get("last_sql_error") is None

    history = final_state.get("sql_history") or []
    assert len(history) >= 2
    assert "LIMIT" not in history[0]["sql"].upper()
    assert "LIMIT" in history[-1]["sql"].upper()


def test_routing_node_sets_cross_source_mode_when_multiple_datasources_exist(sqlite_ds):
    from backend.agents.pipeline.nodes.routing import routing_node
    from backend.agents.pipeline.state import build_initial_state
    from backend.agents.pipeline.config import PipelineConfig
    from backend.agents.tools.datasource_manager import set_datasource_handler

    # Register two datasources so routing can expose available_datasources
    set_datasource_handler(1, sqlite_ds)
    set_datasource_handler(2, sqlite_ds)

    dummy_llm = _ScriptedLLM(responses=[])
    config = PipelineConfig(llm=dummy_llm, llm_with_tools=dummy_llm, tools=[], verbose=False)

    state = build_initial_state(
        datasource_id=1,
        question="跨数据源联合查询：把两个数据源的数据合并看看",
    )
    out = routing_node(state, config)

    assert out.get("cross_source_mode") is True
    assert isinstance(out.get("available_datasources"), list)
    ids = {d["id"] for d in out["available_datasources"]}
    assert {1, 2} <= ids

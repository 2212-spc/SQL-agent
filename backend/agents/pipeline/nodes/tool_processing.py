"""
Tool output processing node.
"""
import json
import logging
from typing import Dict, Any

from langchain_core.messages import AIMessage, ToolMessage

from backend.agents.pipeline.state import AgentState
from backend.agents.pipeline.config import PipelineConfig
from backend.core.config import settings

logger = logging.getLogger(__name__)


def process_tool_output_node(state: AgentState, config: PipelineConfig) -> dict:
    """
    Process tool output node (P3 enhanced: integrated auto-learning).
    """
    from backend.modules.rag.few_shot import few_shot_service

    messages = state["messages"]
    sql_history = state.get("sql_history", [])
    error_count = state.get("error_count", 0)
    question = state.get("question", "")
    datasource_id = state.get("datasource_id")

    # Scan all tool messages from this step
    tool_messages = []
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage):
            tool_messages.append(msg)
        elif isinstance(msg, AIMessage):
            break

    if not tool_messages:
        # LangGraph may treat an empty messages update as a no-op and raise an
        # "Must write to at least one of [...]" error. Always write something.
        existing = state.get("intermediate_results") or {}
        return {"intermediate_results": {**existing, "_tool_processing": {"status": "no_tool_messages"}}}

    update_dict: Dict[str, Any] = {}

    for tool_msg in tool_messages:
        try:
            content = tool_msg.content
            if isinstance(content, str):
                try:
                    result = json.loads(content)
                except Exception:
                    result = {"content": content}
            else:
                result = content

            if isinstance(result, dict):
                # Capture schema into state (Phase 1.2)
                # get_datasource_schema returns {"schema": "...", ...} (not "tables"),
                # so we cache the whole payload to enable later prompt reuse.
                tool_name = getattr(tool_msg, "name", "")
                if tool_name == "get_datasource_schema" and "schema" in result:
                    update_dict["schema_cache"] = result

                # Check for SQL execution result
                if "success" in result and ("sql" in result or "query_text" in result):
                    executed_sql = result.get("query_text") or result.get("sql") or ""

                    sql_entry = {
                        "sql": executed_sql,
                        "success": result.get("success", False),
                        "error": result.get("error_message"),
                        "attempt": error_count + 1,
                    }
                    sql_history.append(sql_entry)

                    if not result.get("success"):
                        if config.verbose:
                            logger.warning(f"SQL execution failed: {result.get('error_message')}")
                        update_dict.update({
                            "sql_history": sql_history,
                            "last_sql": executed_sql,
                            "last_sql_error": result.get("error_message"),
                            "error_count": error_count + 1,
                        })
                    else:
                        # Success - save result data
                        query_data = {
                            "data": result.get("data", []),
                            "columns": result.get("columns", []),
                            "row_count": result.get("row_count", 0),
                            "sql": executed_sql,
                        }

                        update_dict.update({
                            "sql_history": sql_history,
                            "last_sql": executed_sql,
                            "last_sql_error": None,
                            "error_count": 0,
                            "query_result_data": query_data,
                        })

                        if getattr(settings, "LEARNING_ENABLE", True):
                            # P3: Auto-learn from successful SQL
                            try:
                                execution_time_ms = result.get("execution_time_ms", 0)
                                row_count = result.get("row_count", 0)
                                few_shot_service.learn_from_success(
                                    question=question,
                                    sql=executed_sql,
                                    datasource_id=datasource_id,
                                    execution_time_ms=execution_time_ms,
                                    row_count=row_count,
                                    quality_threshold=0.7,
                                    similarity_threshold=0.85,
                                )
                            except Exception as e:
                                logger.warning(f"Auto-learning failed: {e}")

                            # Enhancement 3: Learn JOIN relationships from successful SQL
                            if "JOIN" in executed_sql.upper() and datasource_id is not None:
                                try:
                                    from backend.modules.rag.schema_relationships import schema_relationship_service
                                    schema_relationship_service.learn_from_sql(datasource_id, executed_sql)
                                except Exception as e:
                                    logger.warning(f"JOIN relationship learning failed: {e}")

                # Enhancement 3: Discover relationships from schema metadata (only when structured tables exist)
                if tool_name == "get_datasource_schema" and "tables" in result and isinstance(result.get("tables"), list):
                    if datasource_id is not None:
                        try:
                            from backend.modules.rag.schema_relationships import schema_relationship_service
                            schema_relationship_service.discover_from_schema(datasource_id, result)
                        except Exception as e:
                            logger.warning(f"Schema relationship discovery failed: {e}")

        except Exception as e:
            logger.error(f"Error processing tool output: {e}")

    if not update_dict:
        existing = state.get("intermediate_results") or {}
        update_dict["intermediate_results"] = {
            **existing,
            "_tool_processing": {
                "status": "no_state_updates",
                "tool_count": len(tool_messages),
                "tool_names": [getattr(m, "name", "") for m in tool_messages][:10],
            },
        }

    return update_dict

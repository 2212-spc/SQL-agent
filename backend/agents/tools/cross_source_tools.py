"""Cross-source tools - unified schema and SQL execution.

Provides two LangChain tools:
- get_cross_source_schema(datasource_ids): returns unified DuckDB schema + table mapping + join suggestions
- execute_cross_source_sql(datasource_ids, sql, limit): executes SQL against the unified engine

Unified table naming: ds{datasource_id}_{original_table_name}
"""

from __future__ import annotations

import json
import logging
from typing import Optional, List

from langchain_core.tools import tool

from .datasource_manager import get_datasource_handler, get_all_datasource_ids
from backend.core.unified_engine import UnifiedQueryEngine
from backend.core.config import settings

logger = logging.getLogger(__name__)

_unified_engine: Optional[UnifiedQueryEngine] = None


def _get_or_create_engine(datasource_ids: List[int], max_rows: Optional[int] = None) -> UnifiedQueryEngine:
    """Create (or reuse) a UnifiedQueryEngine with the specified datasources registered."""
    global _unified_engine

    if max_rows is None:
        max_rows = getattr(settings, "UNIFIED_ENGINE_MAX_IMPORT_ROWS", 100_000)
    if isinstance(max_rows, int) and max_rows <= 0:
        max_rows = None

    if _unified_engine is not None:
        existing_ds = _unified_engine._registered_datasources
        if all(ds_id in existing_ds for ds_id in datasource_ids):
            return _unified_engine
        _unified_engine.close()
        _unified_engine = None

    engine = UnifiedQueryEngine()
    for ds_id in datasource_ids:
        ds = get_datasource_handler(ds_id)
        if ds is None:
            logger.warning(f"Datasource {ds_id} not found; skip registration")
            continue
        engine.register_datasource(ds_id, ds, max_rows=max_rows)

    _unified_engine = engine
    return engine


def close_unified_engine() -> None:
    """Close the global unified engine (call on session end)."""
    global _unified_engine
    if _unified_engine is not None:
        _unified_engine.close()
        _unified_engine = None


@tool
def get_cross_source_schema(datasource_ids: List[int]) -> str:
    """Get unified schema for multiple datasources (DuckDB), including join suggestions."""

    if not datasource_ids:
        return json.dumps({"error": "Please provide at least one datasource_id"}, ensure_ascii=False)

    missing = [ds_id for ds_id in datasource_ids if get_datasource_handler(ds_id) is None]
    if missing:
        return json.dumps(
            {
                "error": f"Missing datasources: {missing}",
                "available_datasource_ids": get_all_datasource_ids(),
            },
            ensure_ascii=False,
        )

    try:
        max_rows = getattr(settings, "UNIFIED_ENGINE_MAX_IMPORT_ROWS", 100_000)
        engine = _get_or_create_engine(datasource_ids, max_rows=None if (isinstance(max_rows, int) and max_rows <= 0) else max_rows)
        schema_text = engine.get_unified_schema_text()
        registered = engine.get_registered_tables()

        table_mapping = {
            reg.unified_table_name: {
                "datasource_id": reg.datasource_id,
                "original_table": reg.original_table_name,
                "type": reg.datasource_type,
                "row_count": reg.row_count,
                "columns": reg.columns,
            }
            for reg in registered
        }

        return json.dumps(
            {
                "schema": schema_text,
                "table_mapping": table_mapping,
                "join_suggestions": engine.infer_join_suggestions(max_suggestions=12),
                "alignment_views": engine.get_alignment_views(),
                "max_import_rows": max_rows,
                "datasource_count": len(datasource_ids),
                "table_count": len(registered),
                "usage_hint": (
                    "Use unified table names like ds1_orders, ds2_customers in SQL. "
                    "You can JOIN tables across different datasources directly. "
                    "Prefer join_suggestions when choosing join keys."
                ),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    except Exception as e:
        logger.error(f"Failed to get cross-source schema: {e}")
        return json.dumps({"error": f"Failed to get cross-source schema: {str(e)}"}, ensure_ascii=False)


@tool
def execute_cross_source_sql(datasource_ids: List[int], sql: str, limit: int = 1000) -> str:
    """Execute cross-source SQL using DuckDB unified engine."""

    if not datasource_ids:
        return json.dumps({"success": False, "error_message": "Please provide datasource_ids"}, ensure_ascii=False)

    missing = [ds_id for ds_id in datasource_ids if get_datasource_handler(ds_id) is None]
    if missing:
        return json.dumps({"success": False, "error_message": f"Missing datasources: {missing}"}, ensure_ascii=False)

    limit = min(int(limit or 1000), 10000)

    try:
        engine = _get_or_create_engine(datasource_ids)
        result = engine.execute_query(sql, limit=limit)
        return json.dumps(
            {
                "success": result.success,
                "query_text": sql,
                "data": result.data,
                "columns": result.columns,
                "row_count": result.row_count,
                "execution_time_ms": result.execution_time_ms,
                "error_message": result.error_message,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )

    except Exception as e:
        logger.error(f"Cross-source SQL execution error: {e}\nSQL: {sql}")
        return json.dumps(
            {"success": False, "error_message": f"Cross-source SQL execution failed: {str(e)}", "query_text": sql},
            ensure_ascii=False,
        )

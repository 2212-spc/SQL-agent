"""
Correction prompt builder for SQL error recovery.

Phase 3.2: Uses ErrorClassifier for targeted correction prompts
instead of a single generic correction message.
"""
from __future__ import annotations

from typing import List, Optional

from .error_classifier import classify_error, ErrorType


def build_correction_prompt(
    datasource_id: int,
    failed_sql: str,
    error_message: str,
    *,
    cross_source_mode: bool = False,
    selected_datasource_ids: Optional[List[int]] = None,
) -> str:
    """
    Build a targeted correction prompt based on error classification.

    Strategy per error type:
    - TABLE_NOT_FOUND → re-fetch schema, find correct table name
    - COLUMN_NOT_FOUND → check schema columns, fix column reference
    - GROUP_BY_ERROR → fix aggregation / GROUP BY clause
    - TYPE_MISMATCH → add CAST or adjust comparison
    - AMBIGUOUS_COLUMN → qualify with table alias
    - SYNTAX_ERROR → direct syntax fix
    - TIMEOUT → simplify query
    - UNKNOWN → generic correction
    """
    classified = classify_error(error_message)
    error_type = classified.error_type
    entity = classified.extracted_entity

    datasource_ids: List[int] = []
    if cross_source_mode and isinstance(selected_datasource_ids, list) and selected_datasource_ids:
        for x in selected_datasource_ids:
            try:
                datasource_ids.append(int(x))
            except Exception:
                continue
    if not datasource_ids:
        datasource_ids = [datasource_id]

    # Build error-specific guidance
    guidance = _ERROR_GUIDANCE.get(error_type, _GENERIC_GUIDANCE)
    if callable(guidance):
        try:
            specific_instructions = guidance(
                datasource_id,
                entity,
                cross_source_mode=cross_source_mode,
                datasource_ids=datasource_ids,
            )
        except TypeError:
            specific_instructions = guidance(datasource_id, entity)
    else:
        specific_instructions = guidance

    ds_constraint_line = (
        f"- datasource_ids={datasource_ids}"
        if cross_source_mode and len(datasource_ids) > 1
        else f"- datasource_id={datasource_id}"
    )
    exec_line = (
        f'修正后调用 execute_cross_source_sql(datasource_ids={datasource_ids}, sql="修正后的SQL")'
        if cross_source_mode and len(datasource_ids) > 1
        else f'修正后调用 execute_sql(datasource_id={datasource_id}, sql="修正后的SQL")'
    )
    extra_constraints = ""
    if cross_source_mode and len(datasource_ids) > 1:
        extra_constraints = (
            "- 当前处于跨数据源查询模式（DuckDB），必须使用统一表名 ds{datasource_id}_...（例如 ds1_orders, ds2_customers）\n"
            "- 如果 schema 返回 alignment_views，优先使用 {table}__norm 视图及 *_id__norm 作为 JOIN 键\n"
        )

    return f"""<CORRECTION>
SQL执行失败，请按以下指导修正。

<ERROR_INFO>
错误类型: {error_type.value}
错误信息: {error_message}
{f'问题实体: {entity}' if entity else ''}
</ERROR_INFO>

<FAILED_SQL>
{failed_sql}
</FAILED_SQL>

<FIX_STRATEGY>
{specific_instructions}
</FIX_STRATEGY>

<CONSTRAINTS>
{ds_constraint_line}
- 列别名必须为英文
- 必须包含LIMIT子句
- 不要添加用户未要求的列
{extra_constraints}- {exec_line}
</CONSTRAINTS>
</CORRECTION>"""


def _table_not_found_guidance(
    datasource_id: int,
    entity: str = None,
    *,
    cross_source_mode: bool = False,
    datasource_ids: Optional[List[int]] = None,
) -> str:
    entity_hint = f"'{entity}' " if entity else ""
    if cross_source_mode and datasource_ids and len(datasource_ids) > 1:
        return f"""表名{entity_hint}不存在。
1. 调用 get_cross_source_schema(datasource_ids={datasource_ids}) 获取统一Schema（包含统一表名 ds{{id}}_*）
2. 将 SQL 中的表名替换为 schema 返回的统一表名（例如 ds1_orders, ds2_customers）
3. 如有 alignment_views，可优先使用 {{table}}__norm 视图提高 JOIN 成功率"""
    return f"""表名{entity_hint}不存在。
1. 调用 get_datasource_schema(datasource_id={datasource_id}) 重新获取正确的表名
2. 根据Schema中的实际表名修正SQL
3. 注意表名大小写和拼写"""


def _column_not_found_guidance(
    datasource_id: int,
    entity: str = None,
    *,
    cross_source_mode: bool = False,
    datasource_ids: Optional[List[int]] = None,
) -> str:
    entity_hint = f"'{entity}' " if entity else ""
    if cross_source_mode and datasource_ids and len(datasource_ids) > 1:
        return f"""列名{entity_hint}不存在。
1. 调用 get_cross_source_schema(datasource_ids={datasource_ids}) 查看统一Schema中对应表的列名
2. 修正 SQL 中的列引用（注意表别名+列名）
3. 如涉及 JOIN，请优先使用 join_suggestions 中推荐的连接键"""
    return f"""列名{entity_hint}不存在。
1. 调用 get_datasource_schema(datasource_id={datasource_id}) 查看正确的列名
2. 检查列名拼写和大小写
3. 确认该列确实属于所引用的表"""


def _group_by_guidance(datasource_id: int, entity: str = None) -> str:
    return """GROUP BY 错误。
1. 确保所有非聚合列都出现在 GROUP BY 中
2. 或者将多余的 SELECT 列用聚合函数包裹
3. 检查 SELECT 和 GROUP BY 的列是否一致"""


def _type_mismatch_guidance(datasource_id: int, entity: str = None) -> str:
    return """数据类型不匹配。
1. 检查 WHERE 条件中值的类型（字符串需加引号，数字不加）
2. 使用 CAST(column AS target_type) 进行类型转换
3. 日期比较使用正确的日期格式"""


def _ambiguous_column_guidance(datasource_id: int, entity: str = None) -> str:
    entity_hint = f"'{entity}' " if entity else ""
    return f"""列名{entity_hint}在多个表中存在，引用不明确。
1. 为所有列添加表别名前缀（如 a.column_name）
2. 确保JOIN的表都有别名
3. 修正后重新执行"""


def _syntax_guidance(datasource_id: int, entity: str = None) -> str:
    return """SQL语法错误。
1. 检查SQL关键字拼写（SELECT, FROM, WHERE, GROUP BY, ORDER BY）
2. 检查括号、引号是否配对
3. 检查逗号分隔是否正确
4. 直接修正语法错误后重新执行"""


def _timeout_guidance(datasource_id: int, entity: str = None) -> str:
    return """查询超时，SQL过于复杂或数据量过大。
1. 减少 LIMIT 数量
2. 简化 JOIN 条件
3. 减少子查询嵌套
4. 添加 WHERE 条件缩小数据范围"""


_GENERIC_GUIDANCE = """未知错误。
1. 仔细阅读错误信息
2. 检查SQL中可能的问题
3. 修正后重新执行"""


_ERROR_GUIDANCE = {
    ErrorType.TABLE_NOT_FOUND: _table_not_found_guidance,
    ErrorType.COLUMN_NOT_FOUND: _column_not_found_guidance,
    ErrorType.GROUP_BY_ERROR: _group_by_guidance,
    ErrorType.TYPE_MISMATCH: _type_mismatch_guidance,
    ErrorType.AMBIGUOUS_COLUMN: _ambiguous_column_guidance,
    ErrorType.SYNTAX_ERROR: _syntax_guidance,
    ErrorType.TIMEOUT: _timeout_guidance,
    ErrorType.UNKNOWN: _GENERIC_GUIDANCE,
}

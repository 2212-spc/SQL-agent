"""
工具模块 - 参考JoyAgent的工具模块化设计

JoyAgent的tool设计特点（26个独立工具文件）：
1. 每个工具一个文件，便于维护
2. 统一的工具注册机制
3. 工具分类清晰

本模块结构：
- schema_tools.py: Schema相关工具
- sql_tools.py: SQL执行和验证工具
- analysis_tools.py: 数据分析工具
- export_tools.py: 数据导出工具

使用方式:
    from backend.agents.tools import get_all_tools
    
    tools = get_all_tools()
"""
from typing import List
from langchain_core.tools import BaseTool

from .schema_tools import get_datasource_schema, get_table_sample
from .catalog_tools import list_datasources
from .discovery_tools import discover_and_register_datasources, get_catalog_snapshot
from .sql_tools import execute_sql, validate_sql, query_data
from .analysis_tools import analyze_columns, detect_trends, generate_summary
from .cross_source_tools import (
    get_cross_source_schema,
    execute_cross_source_sql,
    close_unified_engine,
)
from .datasource_manager import (
    set_datasource_handler,
    get_datasource_handler,
    clear_datasource_cache,
    get_all_datasource_ids,
    datasource_manager,
)


def get_all_tools() -> List[BaseTool]:
    """
    获取所有工具列表
    
    工具优先级（按LLM调用频率排序）：
    1. get_datasource_schema - 必须先了解数据结构
    2. execute_sql - 核心查询工具（最强大）
    3. validate_sql - SQL验证（在执行前）
    4. get_table_sample - 快速查看数据
    5. query_data - 简单查询（向后兼容）
    6. analyze_columns - 统计分析
    7. detect_trends - 趋势分析
    8. generate_summary - 结果总结
    """
    return [
        list_datasources,
        discover_and_register_datasources,
        get_catalog_snapshot,
        get_datasource_schema,
        execute_sql,
        validate_sql,
        get_table_sample,
        query_data,
        analyze_columns,
        detect_trends,
        generate_summary,
        # Cross-source tools (Phase 2)
        get_cross_source_schema,
        execute_cross_source_sql,
    ]


# 向后兼容的别名
def get_tools():
    """获取所有工具（向后兼容）"""
    return get_all_tools()










import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

# Add project root to path
sys.path.append(str(Path(__file__).parents[1]))

from backend.modules.rag.schema_embedding import schema_embedding_service
from backend.agents.tools import get_datasource_schema, _datasource_cache
from backend.core.config import settings

# Enable verbose
settings.LANGGRAPH_VERBOSE = True

def mock_datasource():
    """创建一个模拟的数据源，包含大量表"""
    mock_ds = MagicMock()
    
    # 模拟 50 张表
    all_tables = []
    # 1. 核心业务表
    all_tables.append({"table_name": "t_orders", "comment": "销售订单表 sales amount", "columns": [{"name": "id"}, {"name": "amount"}]})
    all_tables.append({"table_name": "t_users", "comment": "注册用户信息 user names", "columns": [{"name": "id"}, {"name": "name"}]})
    all_tables.append({"table_name": "t_products", "comment": "商品库存与价格", "columns": [{"name": "id"}, {"name": "price"}]})
    
    # 2. 干扰表 (日志、配置、临时表)
    for i in range(47):
        all_tables.append({
            "table_name": f"sys_log_{i}", 
            "comment": f"系统日志分表 {i}", 
            "columns": [{"name": "id"}, {"name": "msg"}]
        })
        
    # 索引这些表
    print(">>> Indexing 50 tables...")
    schema_embedding_service.index_tables(datasource_id=999, tables=all_tables)
    
    # Mock get_table_schema behavior
    def get_table_schema_mock(table_name):
        # Return a mock that can handle both to_llm_text and to_dict
        m = MagicMock()
        m.to_llm_text.return_value = f"Table: {table_name} (Mocked Schema)"
        # to_dict must return a serializable dict, not another Mock
        m.to_dict.return_value = {
            "table_name": table_name, 
            "comment": f"Mock schema for {table_name}",
            "columns": [{"name": "id", "type": "int"}, {"name": "val", "type": "string"}]
        }
        return m
    
    mock_ds.get_table_schema.side_effect = get_table_schema_mock
    
    return mock_ds

async def main():
    # 1. Setup Mock Datasource
    ds_id = 999
    _datasource_cache[ds_id] = mock_datasource()
    
    print("\n>>> TEST 1: Retrieve without filter (Simulation of old behavior)")
    # 我们不传 query，预期这在真实场景会很慢或返回过多数据，这里仅打印提示
    # 由于我们没有实现全量 mock 的 get_all_schemas_text，这里跳过或预期报错
    # result = get_datasource_schema.invoke({"datasource_id": ds_id})
    # print(result[:100] + "...") 
    
    print("\n>>> TEST 2: Retrieve with semantic filter (New behavior)")
    query = "Show me the sales amount and user names"
    print(f"Query: {query}")
    
    # 调用工具
    result_json = get_datasource_schema.invoke({
        "datasource_id": ds_id, 
        "query": query,
        "format": "json"
    })
    
    print("\nResult:")
    print(result_json)
    
    # 验证逻辑
    if "t_orders" in result_json and "t_users" in result_json:
        print("\n✅ SUCCESS: Retrieved 't_orders' and 't_users'")
    else:
        print("\n❌ FAILURE: Missed core tables")
        
    if "sys_log" not in result_json:
        print("✅ SUCCESS: Filtered out 'sys_log' tables")
    else:
        print("❌ FAILURE: Included irrelevant 'sys_log' tables")

if __name__ == "__main__":
    asyncio.run(main())

import asyncio
import sys
import logging
from pathlib import Path
from unittest.mock import MagicMock

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

# Add project root to path
sys.path.append(str(Path(__file__).parents[1]))

from backend.modules.rag.terminology import terminology_service
from backend.modules.rag.schema_embedding import schema_embedding_service
from backend.agents.sqlbot_agent import SQLBotAgent
from backend.agents.tools import _datasource_cache
from backend.core.config import settings

# Enable verbose
settings.LANGGRAPH_VERBOSE = True

def create_mock_datasource(ds_id):
    """Create a mock datasource with marketing data"""
    mock_ds = MagicMock()
    
    # Define Table Metadata
    marketing_table = {
        "table_name": "marketing_spend", 
        "comment": "Monthly marketing spend by channel",
        "columns": [
            {"name": "channel", "type": "varchar", "comment": "Channel Name"},
            {"name": "spend_amount", "type": "decimal", "comment": "Cost"},
            {"name": "month", "type": "varchar", "comment": "Month"}
        ]
    }
    
    revenue_table = {
        "table_name": "channel_revenue", 
        "comment": "Monthly revenue by channel",
        "columns": [
            {"name": "channel", "type": "varchar", "comment": "Channel Name"},
            {"name": "revenue_amount", "type": "decimal", "comment": "Revenue"},
            {"name": "month", "type": "varchar", "comment": "Month"}
        ]
    }
    
    # Index tables for RAG
    print(f"Index tables for ds_id={ds_id}...")
    schema_embedding_service.index_tables(ds_id, [marketing_table, revenue_table])
    
    # Mock Tables
    t1 = MagicMock()
    t1.name = "marketing_spend"
    t2 = MagicMock()
    t2.name = "channel_revenue"
    
    mock_ds.get_tables.return_value = [t1, t2]
    
    # Mock Schema
    def get_table_schema_mock(table_name):
        schema = MagicMock()
        if table_name == "marketing_spend":
            schema.to_llm_text.return_value = """
Table: marketing_spend
Description: Monthly marketing spend by channel
Columns:
- channel (varchar) [Channel Name] (e.g., Google, Facebook)
- spend_amount (decimal) [Cost]
- month (varchar) [Month]
"""
            schema.to_dict.return_value = marketing_table
        elif table_name == "channel_revenue":
            schema.to_llm_text.return_value = """
Table: channel_revenue
Description: Monthly revenue by channel
Columns:
- channel (varchar) [Channel Name]
- revenue_amount (decimal) [Revenue]
- month (varchar) [Month]
"""
            schema.to_dict.return_value = revenue_table
        return schema
    
    mock_ds.get_table_schema.side_effect = get_table_schema_mock
    
    # Mock get_all_schemas_text for simple retrieval
    mock_ds.get_all_schemas_text.return_value = """
Table: marketing_spend
Columns: channel, spend_amount, month

Table: channel_revenue
Columns: channel, revenue_amount, month
"""

    # Mock Execution
    def execute_query_mock(sql, limit=1000):
        print(f"\n[DEBUG] execute_query called: {sql}")
        res = MagicMock()
        res.success = True
        
        # Return result that matches the expected complex query
        res.data = [{
            "channel": "Google", 
            "total_spend": 1000.0,
            "total_revenue": 2500.0,
            "net_profit": 1500.0,
            "roi_percentage": 150.0,
            "roi_ratio": 2.5
        }]
        res.columns = ["channel", "total_spend", "total_revenue", "net_profit", "roi_percentage", "roi_ratio"]
        res.row_count = 1
        res.execution_time_ms = 10
        res.error_message = None
        return res
        
    mock_ds.execute_query.side_effect = execute_query_mock
    
    # Mock Sample Data
    def get_sample_data_mock(table_name, limit=10):
        print(f"\n[DEBUG] get_sample_data called: {table_name}")
        res = MagicMock()
        res.success = True
        if table_name == "marketing_spend":
            res.data = [{"channel": "Google", "spend_amount": 1000, "month": "2023-01"}]
            res.columns = ["channel", "spend_amount", "month"]
        else:
            res.data = [{"channel": "Google", "revenue_amount": 2500, "month": "2023-01"}]
            res.columns = ["channel", "revenue_amount", "month"]
        res.row_count = 1
        return res
        
    mock_ds.get_sample_data.side_effect = get_sample_data_mock
    
    return mock_ds

async def main():
    print(">>> Setting up RAG Verification Environment...")
    
    # 1. Inject Knowledge
    term = "ROI"
    definition = "Return on Investment, calculated as (revenue_amount - spend_amount) / spend_amount * 100"
    terminology_service.add_terminology(term, definition)
    print(f"✅ Injected Terminology: {term} -> {definition}")
    
    # 2. Setup Mock Datasource
    ds_id = 1
    _datasource_cache[ds_id] = create_mock_datasource(ds_id)
    print("✅ Mock Datasource 'Marketing DB' Ready")
    
    # 3. Run Agent
    agent = SQLBotAgent(verbose=True)
    question = "Calculate the ROI for each marketing channel"
    print(f"\n>>> Agent Question: {question}")
    
    try:
        # Note: SQLBotAgent might not accept config in run(), so we rely on default
        result = await agent.run(datasource_id=ds_id, question=question)
        
        print("\n>>> Verification Results:")
        
        # Debug Output
        print(f"Success: {result.get('success')}")
        sql_history = result.get('sql_history', [])
        
        if not sql_history:
            # Fallback check: look for SQL in logs or debug print
            # But let's check if the result object has anything
            print(f"Result keys: {result.keys()}")
            
        if not sql_history:
            print("❌ FAILURE: No SQL generated in history")
            return

        # Find the first non-empty SQL
        generated_sql = ""
        for entry in sql_history:
            if entry.get('sql'):
                generated_sql = entry['sql']
                break
        
        if not generated_sql:
            print("❌ FAILURE: Generated SQL is empty (checked all history)")
            return
            
        print(f"Generated SQL:\n{generated_sql}")
        
        # Normalize for checking
        sql_lower = generated_sql.lower()
        
        # Verify Formula
        has_subtraction = "-" in sql_lower
        has_division = "/" in sql_lower
        
        if has_subtraction and has_division:
             print("\n✅ SUCCESS: SQL contains ROI calculation logic (- and /)")
        else:
             print("\n❌ FAILURE: SQL missing calculation logic")
             
        # Check if joined
        if "join" in sql_lower and "marketing_spend" in sql_lower and "channel_revenue" in sql_lower:
            print("✅ SUCCESS: Correctly joined spend and revenue tables")
        else:
            print("❌ FAILURE: Did not join required tables")

    except Exception as e:
        print(f"❌ ERROR: {e}")
        # Print mock calls to debug
        print("\nMock Datasource Calls:")
        print(_datasource_cache[ds_id].mock_calls)

if __name__ == "__main__":
    asyncio.run(main())

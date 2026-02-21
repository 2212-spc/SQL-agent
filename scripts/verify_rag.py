import asyncio
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parents[1]))

from backend.modules.rag.terminology import terminology_service
from backend.modules.rag.few_shot import few_shot_service
from backend.agents.sqlbot_agent import SQLBotAgent
from backend.core.config import settings

# Enable verbose
settings.LANGGRAPH_VERBOSE = True

async def main():
    print(">>> Initializing RAG Knowledge Base...")
    
    # 1. Add Terminology
    # 假设我们有一个业务术语 "ROI" (投资回报率)
    term = "ROI"
    definition = "Return on Investment, calculated as (revenue - cost) / cost * 100"
    terminology_service.add_terminology(term, definition)
    print(f"Added Terminology: {term} -> {definition}")
    
    # 2. Add Few-shot Example
    # 假设我们有一个复杂的查询案例
    question = "Who are the high value customers?"
    sql = """
    SELECT c.name, SUM(o.total_amount) as total_spent
    FROM customers c
    JOIN orders o ON c.id = o.customer_id
    WHERE o.status = 'completed'
    GROUP BY c.name
    HAVING total_spent > 10000
    ORDER BY total_spent DESC
    """
    few_shot_service.add_example(question, sql, "High value customers definition")
    print(f"Added Few-shot Example for: {question}")
    
    print("\n>>> Running Agent with RAG...")
    
    # Initialize Agent
    agent = SQLBotAgent(verbose=True)
    
    # Test Question using the terminology
    # 我们问一个涉及 ROI 的问题，看 Agent 是否能利用术语表生成正确的计算公式
    test_question = "Show me the ROI for each marketing channel"
    
    print(f"Question: {test_question}")
    
    # Mock datasource_id (we assume schema fetching might fail or return empty if no DB connected, 
    # but we focus on the first step of SQL generation intent)
    try:
        result = await agent.run(datasource_id=1, question=test_question)
        
        print("\n>>> Analysis Result:")
        print(f"Success: {result['success']}")
        print(f"Thinking: {result['thinking']}")
        
        if result['sql_history']:
            print("\nGenerated SQLs:")
            for entry in result['sql_history']:
                print("-" * 50)
                print(f"SQL: {entry['sql']}")
                print(f"Error: {entry['error']}")
        else:
            print("\nNo SQL generated (likely due to schema fetch failure or other error)")
            
    except Exception as e:
        print(f"Execution failed: {e}")

if __name__ == "__main__":
    asyncio.run(main())

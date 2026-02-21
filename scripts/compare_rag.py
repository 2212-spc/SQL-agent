import asyncio
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parents[1]))

from backend.modules.rag.terminology import terminology_service
from backend.agents.sqlbot_agent import SQLBotAgent
from backend.core.config import settings

# Enable verbose
settings.LANGGRAPH_VERBOSE = True

async def run_test(case_name, use_rag_knowledge):
    print(f"\n{'='*20} {case_name} {'='*20}")
    
    # 1. 准备知识库
    # 我们定义一个特殊的 ROI 公式，与通用常识不同
    # 通用常识: (收入 - 成本) / 成本
    # 我们的特殊业务定义: (收入 - 成本) （假设我们直接用净利润作为ROI的代称，故意制造冲突）
    special_term = "ROI"
    special_definition = "In our company, ROI simply means (Revenue - Cost), representing pure profit amount, NOT a percentage."
    
    if use_rag_knowledge:
        print(f">>> [RAG开启] 注入特殊业务知识: {special_definition}")
        terminology_service.add_terminology(special_term, special_definition)
    else:
        print(f">>> [RAG关闭] 不注入任何知识，依赖 LLM 通用常识")
        # 清空或不添加（由于向量库是持久化的，为了演示对比，我们在 Prompt 里控制或假设没检索到，
        # 但为了严谨，我们这里主要通过'是否添加这条特殊定义'来区分。
        # 注意：如果之前运行过添加，本地库里可能已经有了。
        # 为了对比清晰，我们在 RAG 开启时才添加。
        # 实际严谨对比应该清空库，但这里我们用一个怪异的定义来覆盖常识即可。
        pass

    # 2. 运行 Agent
    agent = SQLBotAgent(verbose=True)
    question = "Calculate the ROI for me based on revenue and cost columns"
    
    # 我们主要看 Thinking 过程中的公式选择
    try:
        # 即使没有数据源，Agent 在 Thinking 阶段也会暴露它的计算逻辑
        result = await agent.run(datasource_id=1, question=question)
        
        print(f"\n>>> [{case_name}] 思考过程摘录:")
        thinking = result['thinking']
        print(thinking)
        
        # 自动判定
        if "percentage" in thinking or "%" in thinking or "/" in thinking:
             print(f"\n🔴 结果判定: 使用了通用公式 (百分比/除法)")
        elif "pure profit" in thinking or "Revenue - Cost" in thinking:
             print(f"\n🟢 结果判定: 使用了我们注入的特殊公式 (减法)")
             
    except Exception as e:
        print(f"Execution failed: {e}")

async def main():
    # ⚠️ 注意：由于 Chroma 是持久化的，为了演示"无 RAG"效果，
    # 理想情况是先清空库。但在简单脚本中，我们先跑一次"无知识"的基准测试
    # (假设这是第一次运行或库里没有 ROI 定义)
    # 或者我们用一个生僻词来测试。
    
    # 为了确保对比效果，我们用两个不同的术语测试，或者手动清理一下库
    # 这里我们采用"生僻术语法"
    
    term = "MagicMetric"
    
    print("\n\n************ TEST 1: WITHOUT RAG (基准测试) ************")
    # 此时库里没有 "MagicMetric" 的定义
    agent = SQLBotAgent(verbose=False)
    q1 = f"Calculate the {term} for sales"
    res1 = await agent.run(datasource_id=1, question=q1)
    print(f"Question: {q1}")
    print(f"Thinking: {res1['thinking']}") 
    # 预期: LLM 会说不知道什么是 MagicMetric，或者瞎猜
    
    print("\n\n************ TEST 2: WITH RAG (注入知识后) ************")
    # 注入知识
    definition = "MagicMetric is calculated as (Sales * 2) + 100"
    terminology_service.add_terminology(term, definition)
    print(f">>> 注入知识: {term} = {definition}")
    
    agent = SQLBotAgent(verbose=False)
    res2 = await agent.run(datasource_id=1, question=q1)
    print(f"Question: {q1}")
    print(f"Thinking: {res2['thinking']}")
    # 预期: LLM 会明确引用 (Sales * 2) + 100

if __name__ == "__main__":
    asyncio.run(main())

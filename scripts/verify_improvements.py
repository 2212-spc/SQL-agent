#!/usr/bin/env python
"""
改进效果检验：对比「未改」与「改进后」的差距与进步

检验项：
1. Query 改写 + Thinking：原问 vs 改写后 query，检索是否更准
2. Value Linking：无列值检索 vs 有列值检索，WHERE 取值是否可链接
3. 分析 CoT：分析类问题是否产出步骤化计划

用法：
  cd langgraph_sqlbot
  python scripts/verify_improvements.py

可选环境变量：
  SKIP_EMBEDDING=1  跳过依赖 Chroma/Embedding 的检索，只测 Query 改写 + Value Linking(BM25)
  RUN_E2E=1         额外跑一次「未改 vs 改进」的 Agent 端到端对比（需数据源 + LLM）
  USE_QUERY_IMPROVEMENTS=0  在 E2E 中作为「未改」基准（Agent 内会读此变量）
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY", "False")

SKIP_EMBEDDING = os.environ.get("SKIP_EMBEDDING", "").strip() == "1"


# 测试用表（带 sample_values 以便 Value Linking 有料）
def get_test_tables():
    return [
        {
            "table_name": "orders",
            "comment": "订单主表",
            "columns": [
                {"name": "order_id", "type": "bigint", "comment": "订单ID"},
                {"name": "city", "type": "varchar(50)", "comment": "城市", "sample_values": ["北京", "上海", "广州", "深圳"]},
                {"name": "province", "type": "varchar(50)", "comment": "省份", "sample_values": ["北京市", "广东省", "浙江省"]},
                {"name": "total_amount", "type": "decimal(18,2)", "comment": "订单总金额"},
            ],
        },
        {
            "table_name": "customers",
            "comment": "客户表",
            "columns": [
                {"name": "customer_id", "type": "bigint", "comment": "客户ID"},
                {"name": "city", "type": "varchar(50)", "comment": "所在城市", "sample_values": ["北京", "上海", "杭州"]},
                {"name": "total_amount", "type": "decimal(18,2)", "comment": "累计消费金额"},
            ],
        },
        {
            "table_name": "sales_daily",
            "comment": "每日销售汇总",
            "columns": [
                {"name": "sale_date", "type": "date", "comment": "销售日期"},
                {"name": "amount", "type": "decimal(18,2)", "comment": "销售额"},
                {"name": "region", "type": "varchar(50)", "comment": "区域", "sample_values": ["华北", "华东", "华南"]},
            ],
        },
    ]


# 测试问题：(问题, 期望命中表名中的至少几个, 是否期望 Value Linking 有城市/区域等)
TEST_QUESTIONS = [
    ("北京的订单金额", ["orders", "customers"], True),   # 期望 value linking 出 北京 -> orders.city
    ("上海客户消费统计", ["customers", "orders"], True),
    ("分析销售趋势", ["sales_daily", "orders"], False),  # 分析类，后面单独测 CoT
    ("各区域销售额", ["sales_daily"], True),
]


def run_baseline(datasource_id: int, question: str, use_embedding: bool):
    """未改：仅用原问做检索，无 Query 改写、无 Value Linking 注入（索引已在 main 中完成）"""
    from backend.modules.rag.value_retriever import value_retriever

    query = question
    value_hits = value_retriever.retrieve(datasource_id, query, top_k=10, include_scores=True)
    table_names_baseline = set()

    if use_embedding:
        try:
            from backend.modules.rag.hybrid_retriever import hybrid_retriever
            ret = hybrid_retriever.retrieve_sync(datasource_id, query, top_k=5)
            table_names_baseline = {r["table_name"] for r in ret}
        except Exception as e:
            print(f"    [Baseline] Embedding 跳过: {e}")
    else:
        from backend.modules.rag.bm25_retriever import bm25_retriever
        ret = bm25_retriever.retrieve(datasource_id, query, top_k=5)
        table_names_baseline = {r["table_name"] for r in ret}

    return {
        "query": query,
        "rewritten_query": None,
        "thinking": None,
        "tables": table_names_baseline,
        "value_linking_count": len(value_hits),
        "value_linking_sample": value_hits[:3],
    }


def run_improved(datasource_id: int, question: str, use_embedding: bool, llm=None):
    """改进后：Query 改写 + 改写后 query 检索 + Value Linking（索引已在 main 中完成）；有 llm 时用 LLM 改写"""
    from backend.modules.rag.value_retriever import value_retriever
    from backend.modules.rag.query_rewrite import query_rewrite_service
    from backend.modules.rag.bm25_retriever import bm25_retriever

    rewrite = query_rewrite_service.rewrite_with_thinking(question, datasource_id=datasource_id, llm=llm)
    query = rewrite.rewritten_query or question

    value_hits = value_retriever.retrieve(datasource_id, query, top_k=10, include_scores=True)
    table_names_improved = set()

    if use_embedding:
        try:
            from backend.modules.rag.hybrid_retriever import hybrid_retriever
            ret = hybrid_retriever.retrieve_sync(datasource_id, query, top_k=5)
            table_names_improved = {r["table_name"] for r in ret}
        except Exception as e:
            print(f"    [Improved] Embedding 跳过: {e}")
    else:
        ret = bm25_retriever.retrieve(datasource_id, query, top_k=5)
        table_names_improved = {r["table_name"] for r in ret}

    return {
        "query": question,
        "rewritten_query": query,
        "thinking": rewrite.thinking,
        "tables": table_names_improved,
        "value_linking_count": len(value_hits),
        "value_linking_sample": value_hits[:3],
    }


def run_analysis_cot(question: str, schema_text: str, llm=None):
    """分析 CoT：是否产出步骤化计划；有 llm 时用 LLM 生成 steps"""
    from backend.modules.rag.analysis_cot import analysis_cot_service
    result = analysis_cot_service.plan_analysis(question, schema_text, llm=llm)
    return {
        "thinking": result.thinking,
        "steps_count": len(result.steps),
        "summary_intent": result.summary_intent,
    }


def _get_llm():
    """从项目配置获取 LLM（.env 中配置 OPENAI_API_KEY 等），失败返回 None"""
    try:
        from backend.core.llm_factory import LLMFactory
        return LLMFactory.from_settings()
    except Exception as e:
        import warnings
        warnings.warn(f"LLM 未配置或不可用，Query 改写/分析 CoT 将用规则回退: {e}", UserWarning)
        return None


def main():
    datasource_id = 99999
    tables = get_test_tables()
    use_embedding = not SKIP_EMBEDDING
    llm = _get_llm()

    print("=" * 60)
    print("  改进效果检验：未改 vs 改进后")
    print("=" * 60)
    print(f"  使用 Embedding/Chroma: {'是' if use_embedding else '否 (仅 BM25 + Value)'}")
    print(f"  使用 LLM (Query 改写 + 分析 CoT): {'是' if llm else '否 (规则回退)'}")
    print()

    # 索引 Value 与 BM25（改进前后共用）
    from backend.modules.rag.value_retriever import value_retriever
    from backend.modules.rag.bm25_retriever import bm25_retriever
    value_retriever.index_tables(datasource_id, tables)
    bm25_retriever.index_tables(datasource_id, tables)
    if use_embedding:
        try:
            from backend.modules.rag.schema_embedding import schema_embedding_service
            from backend.modules.rag.hybrid_retriever import hybrid_retriever
            schema_embedding_service.index_tables(datasource_id, tables)
            hybrid_retriever.index_tables(datasource_id, tables)
        except Exception as e:
            print(f"Embedding 索引失败，将仅用 BM25: {e}")
            use_embedding = False

    results_baseline = []
    results_improved = []

    for question, expected_tables, _ in TEST_QUESTIONS:
        if "分析" in question or "趋势" in question:
            continue  # 分析类单独测 CoT
        print(f"\n--- 问题: 「{question}」 ---")
        base = run_baseline(datasource_id, question, use_embedding)
        impr = run_improved(datasource_id, question, use_embedding, llm=llm)
        results_baseline.append((question, base))
        results_improved.append((question, impr))

        hit_b = sum(1 for t in expected_tables if t in base["tables"])
        hit_i = sum(1 for t in expected_tables if t in impr["tables"])
        print(f"  未改 - 表召回: {hit_b}/{len(expected_tables)} {sorted(base['tables'])}")
        print(f"  未改 - Value Linking 条数: {base['value_linking_count']}")
        print(f"  改进 - 改写 query: {impr['rewritten_query'][:60]}...")
        print(f"  改进 - 表召回: {hit_i}/{len(expected_tables)} {sorted(impr['tables'])}")
        print(f"  改进 - Value Linking 条数: {impr['value_linking_count']}")
        if impr["value_linking_sample"]:
            samples = [f"{v.get('table_name')}.{v.get('column_name')}={v.get('value_str')}" for v in impr["value_linking_sample"]]
            print("  改进 - Value 示例:", samples)

    # 汇总对比
    print("\n" + "=" * 60)
    print("  汇总对比")
    print("=" * 60)
    print(f"{'问题':<25} {'未改-表召回':<12} {'改进-表召回':<12} {'未改-VL数':<10} {'改进-VL数':<10}")
    print("-" * 60)
    for (q, _), (_, base), (_, impr) in zip(
        [(q, exp) for q, exp, _ in TEST_QUESTIONS if "分析" not in q and "趋势" not in q],
        results_baseline,
        results_improved,
    ):
        expected = next(exp for qq, exp, _ in TEST_QUESTIONS if qq == q)
        hit_b = sum(1 for t in expected if t in base["tables"])
        hit_i = sum(1 for t in expected if t in impr["tables"])
        print(f"{q[:22]:<25} {hit_b}/{len(expected):<10} {hit_i}/{len(expected):<10} {base['value_linking_count']:<10} {impr['value_linking_count']:<10}")

    # 分析 CoT 结构检验（有 LLM 时会产出 steps）
    print("\n--- 分析 CoT 接口检验 ---")
    schema_text = "\n".join([f"表: {t['table_name']}\n  " + ", ".join(c["name"] for c in t["columns"]) for t in tables])
    cot = run_analysis_cot("分析销售趋势", schema_text, llm=llm)
    print(f"  summary_intent: {cot['summary_intent']}")
    print(f"  steps_count: {cot['steps_count']}" + (" (LLM 已用)" if llm and cot["steps_count"] else " (无 LLM 或未产出)"))
    print(f"  thinking: {(cot['thinking'] or '')[:80]}...")

    # 可选：E2E 对比（需数据源 + LLM）
    if os.environ.get("RUN_E2E", "").strip() == "1":
        print("\n" + "=" * 60)
        print("  可选：Agent 端到端对比（未改 vs 改进）")
        print("=" * 60)
        print("  设置 USE_QUERY_IMPROVEMENTS=0 跑一次（未改），再设 1 跑一次（改进），")
        print("  对比同一问题的 final_answer / sql_history 即可看出差距。")
        print("  示例：")
        print("    USE_QUERY_IMPROVEMENTS=0 python -c \"import asyncio; from backend.agents.sqlbot_agent import SQLBotAgent; asyncio.run(SQLBotAgent().run(1, '北京的订单金额'))\"")
        print("    USE_QUERY_IMPROVEMENTS=1 python -c \"...\"  # 同上，对比输出")

    print("\n" + "=" * 60)
    print("  检验说明")
    print("=" * 60)
    print("""
1. Query 改写：改进后用「改写后 query」做检索，同义词/关键词扩展可提高表召回。
2. Value Linking：改进后会把列值链接注入 RAG 上下文，写 WHERE 时可参考「表.列.值」。
3. 分析 CoT：分析类问题会生成 thinking + steps，需配置 LLM 后 steps_count 才 >0。

如何看「未改 vs 改进」的差距：
- 本脚本：同一问题下「未改」用原问检索、「改进」用改写+Value Linking，对比表召回与 VL 条数。
- 端到端：USE_QUERY_IMPROVEMENTS=0 跑 Agent（未改），=1 再跑（改进），对比 final_answer / sql_history。
""")


if __name__ == "__main__":
    main()

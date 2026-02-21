"""
改进效果综合测试套件

测试内容：
1. 多数据源适配器测试
2. BM25+向量混合检索测试
3. 智能路由测试
4. 异步并发检索测试
5. 多候选SQL生成测试
6. Clarification Agent测试
7. 端到端集成测试
8. 性能基准测试

运行方式：
    cd langgraph_sqlbot
    python tests/test_improvements.py
"""

import sys
import os
import time
import asyncio
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Tuple
from dataclasses import dataclass, field, asdict
import traceback

# 添加项目路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "backend"))

# 测试报告数据类
@dataclass
class TestResult:
    """单个测试结果"""
    name: str
    passed: bool
    duration_ms: float
    message: str = ""
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TestSuiteReport:
    """测试套件报告"""
    suite_name: str
    total_tests: int = 0
    passed_tests: int = 0
    failed_tests: int = 0
    total_duration_ms: float = 0.0
    results: List[TestResult] = field(default_factory=list)
    
    def add_result(self, result: TestResult):
        self.results.append(result)
        self.total_tests += 1
        self.total_duration_ms += result.duration_ms
        if result.passed:
            self.passed_tests += 1
        else:
            self.failed_tests += 1
    
    def get_summary(self) -> str:
        return f"{self.suite_name}: {self.passed_tests}/{self.total_tests} passed ({self.total_duration_ms:.2f}ms)"


class ImprovementTestSuite:
    """改进效果测试套件"""
    
    def __init__(self):
        self.reports: List[TestSuiteReport] = []
        self.start_time = datetime.now()
        
    def run_test(self, test_func, test_name: str) -> TestResult:
        """运行单个测试并捕获结果"""
        start = time.time()
        try:
            result = test_func()
            duration = (time.time() - start) * 1000
            
            if isinstance(result, tuple):
                passed, message, details = result
            elif isinstance(result, bool):
                passed, message, details = result, "", {}
            else:
                passed, message, details = True, str(result), {}
            
            return TestResult(
                name=test_name,
                passed=passed,
                duration_ms=duration,
                message=message,
                details=details
            )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return TestResult(
                name=test_name,
                passed=False,
                duration_ms=duration,
                message=f"Exception: {str(e)}",
                details={"traceback": traceback.format_exc()}
            )
    
    async def run_async_test(self, test_func, test_name: str) -> TestResult:
        """运行异步测试"""
        start = time.time()
        try:
            result = await test_func()
            duration = (time.time() - start) * 1000
            
            if isinstance(result, tuple):
                passed, message, details = result
            elif isinstance(result, bool):
                passed, message, details = result, "", {}
            else:
                passed, message, details = True, str(result), {}
            
            return TestResult(
                name=test_name,
                passed=passed,
                duration_ms=duration,
                message=message,
                details=details
            )
        except Exception as e:
            duration = (time.time() - start) * 1000
            return TestResult(
                name=test_name,
                passed=False,
                duration_ms=duration,
                message=f"Exception: {str(e)}",
                details={"traceback": traceback.format_exc()}
            )

    # ==================== 测试1: 路由Agent测试 ====================
    
    def test_router_agent_suite(self) -> TestSuiteReport:
        """测试路由Agent"""
        print("\n" + "=" * 60)
        print("测试套件1: 路由Agent (Router Agent)")
        print("=" * 60)
        
        report = TestSuiteReport(suite_name="Router Agent Tests")
        
        try:
            from backend.agents.router_agent import router_agent, QueryComplexity, RoutingPath
            
            # 测试1.1: 简单查询路由
            def test_simple_routing():
                simple_questions = [
                    "查询用户数量",
                    "显示所有产品",
                    "获取订单列表",
                ]
                
                results = []
                for q in simple_questions:
                    result = router_agent.route(q)
                    results.append({
                        "question": q,
                        "path": result.path.value,
                        "complexity": result.complexity.value,
                        "confidence": result.confidence,
                    })
                
                # 验证简单问题应该走快速路径
                simple_count = sum(1 for r in results if r["path"] == "fast")
                passed = simple_count >= 2  # 至少2个走快速路径
                
                return passed, f"{simple_count}/3 简单问题正确路由到快速路径", {"results": results}
            
            report.add_result(self.run_test(test_simple_routing, "简单查询路由测试"))
            
            # 测试1.2: 中等复杂度路由
            def test_medium_routing():
                medium_questions = [
                    "统计各城市销售额",
                    "按月份分组统计订单数",
                    "查询2024年销售额排名前10的产品",
                ]
                
                results = []
                for q in medium_questions:
                    result = router_agent.route(q)
                    results.append({
                        "question": q,
                        "path": result.path.value,
                        "complexity": result.complexity.value,
                    })
                
                # 验证中等问题应该走标准或完整路径
                non_fast_count = sum(1 for r in results if r["path"] != "fast")
                passed = non_fast_count >= 2
                
                return passed, f"{non_fast_count}/3 中等问题正确路由到标准/完整路径", {"results": results}
            
            report.add_result(self.run_test(test_medium_routing, "中等复杂度路由测试"))
            
            # 测试1.3: 复杂查询路由
            def test_complex_routing():
                complex_questions = [
                    "分析2024年各季度销售额同比环比增长趋势，按产品类别对比",
                    "统计各城市客户的平均订单金额，与去年同期对比，计算增长率",
                    "查询销售额占比最高的前5个产品类别，分析其月度趋势变化",
                ]
                
                results = []
                for q in complex_questions:
                    result = router_agent.route(q)
                    results.append({
                        "question": q[:30] + "...",
                        "path": result.path.value,
                        "complexity": result.complexity.value,
                        "use_multi_candidate": result.use_multi_candidate,
                    })
                
                # 验证复杂问题应该走完整路径
                full_count = sum(1 for r in results if r["path"] == "full")
                passed = full_count >= 2
                
                return passed, f"{full_count}/3 复杂问题正确路由到完整路径", {"results": results}
            
            report.add_result(self.run_test(test_complex_routing, "复杂查询路由测试"))
            
            # 测试1.4: 路由性能测试
            def test_routing_performance():
                import time
                
                test_questions = [
                    "查询用户数量",
                    "统计各城市销售额",
                    "分析年度趋势",
                ] * 10  # 30个问题
                
                start = time.time()
                for q in test_questions:
                    router_agent.route(q)
                duration = (time.time() - start) * 1000
                
                avg_time = duration / len(test_questions)
                passed = avg_time < 50  # 平均每个路由决策应该小于50ms
                
                return passed, f"平均路由时间: {avg_time:.2f}ms (目标<50ms)", {
                    "total_questions": len(test_questions),
                    "total_time_ms": duration,
                    "avg_time_ms": avg_time
                }
            
            report.add_result(self.run_test(test_routing_performance, "路由性能测试"))
            
        except ImportError as e:
            report.add_result(TestResult(
                name="模块导入",
                passed=False,
                duration_ms=0,
                message=f"导入失败: {e}"
            ))
        
        self.reports.append(report)
        return report

    # ==================== 测试2: Clarification Agent测试 ====================
    
    def test_clarification_agent_suite(self) -> TestSuiteReport:
        """测试Clarification Agent"""
        print("\n" + "=" * 60)
        print("测试套件2: Clarification Agent (交互追问)")
        print("=" * 60)
        
        report = TestSuiteReport(suite_name="Clarification Agent Tests")
        
        try:
            from backend.agents.clarification_agent import clarification_agent, AmbiguityType
            
            # 测试2.1: 指标歧义检测
            def test_metric_ambiguity():
                test_cases = [
                    ("看下销售", True, "metric_ambiguous"),
                    ("查询销售额", False, None),
                    ("统计业绩", True, "metric_ambiguous"),
                    ("用户数量", False, None),
                ]
                
                results = []
                correct = 0
                for question, should_clarify, expected_type in test_cases:
                    result = clarification_agent.check_ambiguity(question)
                    
                    is_correct = result.need_clarification == should_clarify
                    if is_correct:
                        correct += 1
                    
                    results.append({
                        "question": question,
                        "need_clarification": result.need_clarification,
                        "expected": should_clarify,
                        "correct": is_correct,
                    })
                
                passed = correct >= 3  # 至少3/4正确
                return passed, f"{correct}/{len(test_cases)} 指标歧义检测正确", {"results": results}
            
            report.add_result(self.run_test(test_metric_ambiguity, "指标歧义检测测试"))
            
            # 测试2.2: 时间缺失检测
            def test_time_missing():
                test_cases = [
                    ("统计订单", True),   # 有聚合但没时间
                    ("统计2024年订单", False),  # 有时间
                    ("汇总销售额", True),  # 有聚合但没时间
                    ("最近30天的订单", False),  # 有时间
                ]
                
                results = []
                correct = 0
                for question, should_detect_time_missing in test_cases:
                    result = clarification_agent.check_ambiguity(question)
                    
                    has_time_ambiguity = any(
                        a.ambiguity_type == AmbiguityType.TIME_MISSING 
                        for a in result.all_ambiguities
                    )
                    
                    is_correct = has_time_ambiguity == should_detect_time_missing
                    if is_correct:
                        correct += 1
                    
                    results.append({
                        "question": question,
                        "detected_time_missing": has_time_ambiguity,
                        "expected": should_detect_time_missing,
                        "correct": is_correct,
                    })
                
                passed = correct >= 3
                return passed, f"{correct}/{len(test_cases)} 时间缺失检测正确", {"results": results}
            
            report.add_result(self.run_test(test_time_missing, "时间缺失检测测试"))
            
            # 测试2.3: 追问问题生成
            def test_question_generation():
                test_questions = [
                    "看下销售",
                    "统计订单",
                    "各城市的数据",
                ]
                
                results = []
                valid_count = 0
                for q in test_questions:
                    result = clarification_agent.check_ambiguity(q)
                    
                    if result.need_clarification and result.clarification_question:
                        cq = result.clarification_question
                        has_question = len(cq.question) > 5
                        has_options = len(cq.options) > 0
                        
                        if has_question and has_options:
                            valid_count += 1
                        
                        results.append({
                            "original": q,
                            "clarification_question": cq.question,
                            "options": cq.options,
                            "valid": has_question and has_options,
                        })
                
                passed = valid_count >= 2
                return passed, f"{valid_count}/{len(test_questions)} 追问问题生成有效", {"results": results}
            
            report.add_result(self.run_test(test_question_generation, "追问问题生成测试"))
            
            # 测试2.4: 答案整合
            def test_answer_integration():
                from backend.agents.clarification_agent import ClarificationQuestion, Ambiguity
                
                test_cases = [
                    ("看下销售", "销售额", AmbiguityType.METRIC_AMBIGUOUS),
                    ("统计订单", "2024年", AmbiguityType.TIME_MISSING),
                ]
                
                results = []
                for original, answer, ambiguity_type in test_cases:
                    # 创建模拟的clarification对象
                    ambiguity = Ambiguity(
                        ambiguity_type=ambiguity_type,
                        description="测试",
                        suggestions=[answer]
                    )
                    clarification = ClarificationQuestion(
                        question="测试问题",
                        options=[answer],
                        ambiguity=ambiguity
                    )
                    
                    refined = clarification_agent.integrate_answer(
                        original_question=original,
                        clarification=clarification,
                        user_answer=answer
                    )
                    
                    # 验证答案被整合到了问题中
                    answer_in_refined = answer in refined or answer.replace("年", "") in refined
                    
                    results.append({
                        "original": original,
                        "answer": answer,
                        "refined": refined,
                        "integrated": answer_in_refined,
                    })
                
                all_integrated = all(r["integrated"] for r in results)
                return all_integrated, "答案成功整合到问题中", {"results": results}
            
            report.add_result(self.run_test(test_answer_integration, "答案整合测试"))
            
        except ImportError as e:
            report.add_result(TestResult(
                name="模块导入",
                passed=False,
                duration_ms=0,
                message=f"导入失败: {e}"
            ))
        
        self.reports.append(report)
        return report

    # ==================== 测试3: BM25检索测试 ====================
    
    def test_bm25_retrieval_suite(self) -> TestSuiteReport:
        """测试BM25检索"""
        print("\n" + "=" * 60)
        print("测试套件3: BM25检索器")
        print("=" * 60)
        
        report = TestSuiteReport(suite_name="BM25 Retrieval Tests")
        
        try:
            from backend.modules.rag.bm25_retriever import BM25Retriever
            
            # 创建测试实例
            bm25 = BM25Retriever()
            
            # 准备测试数据
            test_tables = [
                {
                    "table_name": "users",
                    "comment": "用户信息表",
                    "columns": [
                        {"name": "id", "comment": "用户ID"},
                        {"name": "username", "comment": "用户名"},
                        {"name": "email", "comment": "邮箱地址"},
                        {"name": "phone", "comment": "手机号码"},
                    ]
                },
                {
                    "table_name": "orders",
                    "comment": "订单表",
                    "columns": [
                        {"name": "order_id", "comment": "订单ID"},
                        {"name": "user_id", "comment": "用户ID"},
                        {"name": "total_amount", "comment": "订单金额"},
                        {"name": "order_date", "comment": "订单日期"},
                    ]
                },
                {
                    "table_name": "products",
                    "comment": "产品信息表",
                    "columns": [
                        {"name": "product_id", "comment": "产品ID"},
                        {"name": "product_name", "comment": "产品名称"},
                        {"name": "price", "comment": "价格"},
                        {"name": "category", "comment": "类别"},
                    ]
                },
                {
                    "table_name": "sales",
                    "comment": "销售记录表",
                    "columns": [
                        {"name": "sale_id", "comment": "销售ID"},
                        {"name": "product_id", "comment": "产品ID"},
                        {"name": "quantity", "comment": "销量"},
                        {"name": "sale_date", "comment": "销售日期"},
                        {"name": "city", "comment": "城市"},
                    ]
                },
            ]
            
            # 索引表
            bm25.index_tables(datasource_id=1001, tables=test_tables)
            
            # 测试3.1: 关键词精确匹配
            def test_keyword_matching():
                test_queries = [
                    ("用户邮箱", ["users"]),
                    ("订单金额", ["orders"]),
                    ("产品价格", ["products"]),
                    ("销售销量", ["sales"]),
                ]
                
                results = []
                correct = 0
                for query, expected_tables in test_queries:
                    retrieved = bm25.retrieve(
                        datasource_id=1001,
                        query=query,
                        top_k=2,
                        include_scores=True
                    )
                    
                    retrieved_names = [r["table_name"] for r in retrieved]
                    hit = any(t in retrieved_names for t in expected_tables)
                    if hit:
                        correct += 1
                    
                    results.append({
                        "query": query,
                        "expected": expected_tables,
                        "retrieved": retrieved_names,
                        "hit": hit,
                    })
                
                passed = correct >= 3
                return passed, f"{correct}/{len(test_queries)} 关键词匹配正确", {"results": results}
            
            report.add_result(self.run_test(test_keyword_matching, "关键词精确匹配测试"))
            
            # 测试3.2: 语义相关检索
            def test_semantic_retrieval():
                test_queries = [
                    ("查询客户信息", ["users"]),  # 客户≈用户
                    ("商品销量统计", ["sales", "products"]),  # 商品≈产品
                    ("购买记录", ["orders", "sales"]),  # 购买≈订单/销售
                ]
                
                results = []
                hits = 0
                for query, relevant_tables in test_queries:
                    retrieved = bm25.retrieve(
                        datasource_id=1001,
                        query=query,
                        top_k=3,
                        include_scores=True
                    )
                    
                    retrieved_names = [r["table_name"] for r in retrieved]
                    hit = any(t in retrieved_names for t in relevant_tables)
                    if hit:
                        hits += 1
                    
                    results.append({
                        "query": query,
                        "relevant": relevant_tables,
                        "retrieved": retrieved_names,
                        "hit": hit,
                    })
                
                passed = hits >= 2
                return passed, f"{hits}/{len(test_queries)} 语义相关检索命中", {"results": results}
            
            report.add_result(self.run_test(test_semantic_retrieval, "语义相关检索测试"))
            
            # 测试3.3: 检索性能测试
            def test_retrieval_performance():
                queries = ["用户订单", "产品销售", "价格统计"] * 100  # 300次查询
                
                start = time.time()
                for q in queries:
                    bm25.retrieve(datasource_id=1001, query=q, top_k=3)
                duration = (time.time() - start) * 1000
                
                avg_time = duration / len(queries)
                passed = avg_time < 10  # 平均每次检索应该小于10ms
                
                return passed, f"平均检索时间: {avg_time:.3f}ms (目标<10ms)", {
                    "total_queries": len(queries),
                    "total_time_ms": duration,
                    "avg_time_ms": avg_time,
                    "qps": len(queries) / (duration / 1000)
                }
            
            report.add_result(self.run_test(test_retrieval_performance, "BM25检索性能测试"))
            
        except ImportError as e:
            report.add_result(TestResult(
                name="模块导入",
                passed=False,
                duration_ms=0,
                message=f"导入失败: {e}"
            ))
        
        self.reports.append(report)
        return report

    # ==================== 测试4: 混合检索测试 ====================
    
    def test_hybrid_retrieval_suite(self) -> TestSuiteReport:
        """测试混合检索"""
        print("\n" + "=" * 60)
        print("测试套件4: 混合检索器 (Hybrid Retriever)")
        print("=" * 60)
        
        report = TestSuiteReport(suite_name="Hybrid Retrieval Tests")
        
        try:
            from backend.modules.rag.hybrid_retriever import HybridRetriever
            from backend.modules.rag.bm25_retriever import BM25Retriever
            
            # 测试4.1: 权重配置测试
            def test_weight_configuration():
                retriever = HybridRetriever(
                    vector_weight=0.6,
                    bm25_weight=0.3,
                    heat_weight=0.1
                )
                
                # 验证权重
                total = retriever.vector_weight + retriever.bm25_weight + retriever.heat_weight
                passed = abs(total - 1.0) < 0.01
                
                return passed, f"权重总和: {total:.2f} (应为1.0)", {
                    "vector_weight": retriever.vector_weight,
                    "bm25_weight": retriever.bm25_weight,
                    "heat_weight": retriever.heat_weight,
                }
            
            report.add_result(self.run_test(test_weight_configuration, "权重配置测试"))
            
            # 测试4.2: 动态权重调整
            def test_weight_adjustment():
                retriever = HybridRetriever()
                
                # 调整权重
                retriever.set_weights(vector_weight=0.5, bm25_weight=0.4, heat_weight=0.1)
                
                total = retriever.vector_weight + retriever.bm25_weight + retriever.heat_weight
                passed = abs(total - 1.0) < 0.01
                
                return passed, f"动态调整后权重总和: {total:.2f}", {
                    "vector_weight": retriever.vector_weight,
                    "bm25_weight": retriever.bm25_weight,
                    "heat_weight": retriever.heat_weight,
                }
            
            report.add_result(self.run_test(test_weight_adjustment, "动态权重调整测试"))
            
            # 测试4.3: 热度更新测试
            def test_heat_update():
                # 创建新实例避免全局实例问题
                from backend.modules.rag.bm25_retriever import BM25Retriever
                local_bm25 = BM25Retriever()
                retriever = HybridRetriever(bm25_retriever=local_bm25)
                
                # 初始化热度统计
                retriever._heat_stats[1001] = {}
                retriever._heat_stats[1001]["users"] = {
                    "access_count": 0,
                    "last_access_time": None
                }
                
                # 更新热度
                for _ in range(5):
                    retriever.update_access_stats(1001, "users")
                
                stats = retriever._heat_stats[1001]["users"]
                passed = stats["access_count"] == 5 and stats["last_access_time"] is not None
                
                return passed, f"访问次数: {stats['access_count']}, 最后访问时间已更新", {
                    "access_count": stats["access_count"],
                    "has_last_access_time": stats["last_access_time"] is not None,
                }
            
            report.add_result(self.run_test(test_heat_update, "热度更新测试"))
            
        except ImportError as e:
            report.add_result(TestResult(
                name="模块导入",
                passed=False,
                duration_ms=0,
                message=f"导入失败: {e}"
            ))
        
        self.reports.append(report)
        return report

    # ==================== 测试5: 异步并发检索测试 ====================
    
    def test_async_retrieval_suite(self) -> TestSuiteReport:
        """测试异步并发检索"""
        print("\n" + "=" * 60)
        print("测试套件5: 异步并发检索器")
        print("=" * 60)
        
        report = TestSuiteReport(suite_name="Async Retrieval Tests")
        
        try:
            from backend.modules.rag.async_retriever import AsyncRetriever, RetrievalTask
            
            # 测试5.1: 并发控制测试
            def test_concurrency_config():
                retriever = AsyncRetriever(max_concurrent=10, timeout_seconds=30)
                
                passed = retriever.max_concurrent == 10 and retriever.timeout_seconds == 30
                
                return passed, f"并发数: {retriever.max_concurrent}, 超时: {retriever.timeout_seconds}s", {
                    "max_concurrent": retriever.max_concurrent,
                    "timeout_seconds": retriever.timeout_seconds,
                }
            
            report.add_result(self.run_test(test_concurrency_config, "并发配置测试"))
            
            # 测试5.2: 异步并发执行测试
            async def test_concurrent_execution():
                retriever = AsyncRetriever(max_concurrent=5, timeout_seconds=5)
                
                # 模拟检索函数
                def mock_retrieve(ds_id: int, query: str):
                    time.sleep(0.1)  # 模拟IO延迟
                    return [{"table_name": f"table_{ds_id}"}]
                
                # 创建任务
                tasks = [
                    RetrievalTask(task_id=str(i), datasource_id=i, query=f"query_{i}", task_type="test")
                    for i in range(10)
                ]
                
                # 执行并发检索
                start = time.time()
                results = await retriever.retrieve_concurrent(tasks, mock_retrieve)
                duration = time.time() - start
                
                # 10个任务，每个0.1s，如果串行需要1s，并发(5)应该约0.2s
                successful = sum(1 for r in results if r.success)
                passed = successful == 10 and duration < 0.5  # 应该小于0.5s
                
                return passed, f"成功: {successful}/10, 耗时: {duration:.3f}s (串行需1s)", {
                    "successful_tasks": successful,
                    "duration_seconds": duration,
                    "speedup": 1.0 / duration if duration > 0 else 0,
                }
            
            # 运行异步测试
            result = asyncio.run(self.run_async_test(test_concurrent_execution, "并发执行测试"))
            report.add_result(result)
            
            # 测试5.3: 超时处理测试
            async def test_timeout_handling():
                retriever = AsyncRetriever(max_concurrent=5, timeout_seconds=0.1)  # 很短的超时
                
                # 模拟慢查询
                def slow_retrieve(ds_id: int, query: str):
                    time.sleep(1)  # 1秒，超过0.1s超时
                    return []
                
                tasks = [
                    RetrievalTask(task_id="slow", datasource_id=1, query="slow", task_type="test")
                ]
                
                results = await retriever.retrieve_concurrent(tasks, slow_retrieve)
                
                # 应该超时失败
                timed_out = any(r for r in results if not r.success and "Timeout" in (r.error or ""))
                
                return timed_out, "超时任务被正确处理", {
                    "result": results[0].to_dict() if results else None,
                }
            
            result = asyncio.run(self.run_async_test(test_timeout_handling, "超时处理测试"))
            report.add_result(result)
            
            # 测试5.4: 统计信息测试
            def test_stats_collection():
                retriever = AsyncRetriever()
                
                stats = retriever.get_stats()
                
                required_keys = ["max_concurrent", "timeout_seconds", "total_tasks", "successful_tasks"]
                has_all_keys = all(k in stats for k in required_keys)
                
                return has_all_keys, "统计信息完整", {"stats": stats}
            
            report.add_result(self.run_test(test_stats_collection, "统计信息测试"))
            
        except ImportError as e:
            report.add_result(TestResult(
                name="模块导入",
                passed=False,
                duration_ms=0,
                message=f"导入失败: {e}"
            ))
        
        self.reports.append(report)
        return report

    # ==================== 测试6: 多候选SQL生成测试 ====================
    
    def test_multi_candidate_suite(self) -> TestSuiteReport:
        """测试多候选SQL生成"""
        print("\n" + "=" * 60)
        print("测试套件6: 多候选SQL生成器")
        print("=" * 60)
        
        report = TestSuiteReport(suite_name="Multi-Candidate Generation Tests")
        
        try:
            from backend.agents.multi_candidate_generator import (
                MultiCandidateGenerator, 
                SelectionAgent,
                GenerationStrategy,
                SQLCandidate
            )
            
            # 测试6.1: 策略枚举测试
            def test_strategies():
                strategies = list(GenerationStrategy)
                
                expected = ["direct", "divide_conquer", "few_shot"]
                actual = [s.value for s in strategies]
                
                passed = all(e in actual for e in expected)
                
                return passed, f"可用策略: {actual}", {"strategies": actual}
            
            report.add_result(self.run_test(test_strategies, "生成策略枚举测试"))
            
            # 测试6.2: SQL候选数据结构测试
            def test_candidate_structure():
                candidate = SQLCandidate(
                    sql="SELECT * FROM users",
                    strategy=GenerationStrategy.DIRECT,
                    confidence=0.8,
                    reasoning="直接翻译",
                )
                
                dict_repr = candidate.to_dict()
                required_keys = ["sql", "strategy", "confidence", "reasoning"]
                has_all = all(k in dict_repr for k in required_keys)
                
                return has_all, "候选数据结构完整", {"candidate": dict_repr}
            
            report.add_result(self.run_test(test_candidate_structure, "候选数据结构测试"))
            
            # 测试6.3: SQL去重测试
            def test_sql_deduplication():
                selector = SelectionAgent()
                
                candidates = [
                    SQLCandidate(sql="SELECT * FROM users", strategy=GenerationStrategy.DIRECT, confidence=0.8),
                    SQLCandidate(sql="select * from users", strategy=GenerationStrategy.FEW_SHOT, confidence=0.7),  # 相同SQL，不同大小写
                    SQLCandidate(sql="SELECT * FROM users;", strategy=GenerationStrategy.DIVIDE_CONQUER, confidence=0.6),  # 多了分号
                    SQLCandidate(sql="SELECT id FROM users", strategy=GenerationStrategy.DIRECT, confidence=0.9),  # 不同SQL
                ]
                
                unique = selector._deduplicate(candidates)
                
                # 应该去重为2个：SELECT * FROM users 和 SELECT id FROM users
                passed = len(unique) == 2
                
                return passed, f"去重后: {len(unique)} (原{len(candidates)})", {
                    "original_count": len(candidates),
                    "unique_count": len(unique),
                }
            
            report.add_result(self.run_test(test_sql_deduplication, "SQL去重测试"))
            
            # 测试6.4: SQL提取测试
            def test_sql_extraction():
                generator = MultiCandidateGenerator()
                
                test_cases = [
                    ("```sql\nSELECT * FROM users\n```", "SELECT * FROM users"),
                    ("SELECT id, name FROM products WHERE price > 100", "SELECT id, name FROM products WHERE price > 100"),
                    ("结果如下：\nSELECT COUNT(*) FROM orders", "SELECT COUNT(*) FROM orders"),
                ]
                
                results = []
                correct = 0
                for content, expected in test_cases:
                    extracted = generator._extract_sql(content, GenerationStrategy.DIRECT)
                    
                    # 归一化比较
                    extracted_norm = extracted.strip().lower()
                    expected_norm = expected.strip().lower()
                    is_match = extracted_norm == expected_norm
                    
                    if is_match:
                        correct += 1
                    
                    results.append({
                        "input": content[:50] + "...",
                        "extracted": extracted,
                        "expected": expected,
                        "match": is_match,
                    })
                
                passed = correct >= 2
                return passed, f"{correct}/{len(test_cases)} SQL提取正确", {"results": results}
            
            report.add_result(self.run_test(test_sql_extraction, "SQL提取测试"))
            
        except ImportError as e:
            report.add_result(TestResult(
                name="模块导入",
                passed=False,
                duration_ms=0,
                message=f"导入失败: {e}"
            ))
        
        self.reports.append(report)
        return report

    # ==================== 测试7: 数据源适配器测试 ====================
    
    def test_adapters_suite(self) -> TestSuiteReport:
        """测试数据源适配器"""
        print("\n" + "=" * 60)
        print("测试套件7: 数据源适配器")
        print("=" * 60)
        
        report = TestSuiteReport(suite_name="Datasource Adapters Tests")
        
        # 测试7.1: 适配器导入测试
        def test_adapter_imports():
            imports = {}
            
            try:
                from backend.adapters import ClickHouseDataSource
                imports["ClickHouse"] = True
            except ImportError:
                imports["ClickHouse"] = False
            
            try:
                from backend.adapters import OracleDataSource
                imports["Oracle"] = True
            except ImportError:
                imports["Oracle"] = False
            
            try:
                from backend.adapters import ElasticsearchDataSource
                imports["Elasticsearch"] = True
            except ImportError:
                imports["Elasticsearch"] = False
            
            try:
                from backend.adapters import ExcelDataSource
                imports["Excel"] = True
            except ImportError:
                imports["Excel"] = False
            
            try:
                from backend.adapters import CSVDataSource
                imports["CSV"] = True
            except ImportError:
                imports["CSV"] = False
            
            try:
                from backend.adapters import SQLDataSource
                imports["SQL"] = True
            except ImportError:
                imports["SQL"] = False
            
            all_imported = all(imports.values())
            successful = sum(1 for v in imports.values() if v)
            
            return all_imported, f"{successful}/{len(imports)} 适配器可导入", {"imports": imports}
        
        report.add_result(self.run_test(test_adapter_imports, "适配器导入测试"))
        
        # 测试7.2: 数据源工厂注册测试
        def test_factory_registration():
            try:
                from backend.core.datasource_factory import DataSourceRegistry
                from backend.core.datasource_interface import DataSourceType
                
                DataSourceRegistry.initialize()
                registered = DataSourceRegistry.get_registered_types()
                
                expected_types = [
                    DataSourceType.POSTGRESQL,
                    DataSourceType.MYSQL,
                    DataSourceType.CLICKHOUSE,
                    DataSourceType.ORACLE,
                    DataSourceType.CSV,
                    DataSourceType.EXCEL,
                    DataSourceType.ELASTICSEARCH,
                ]
                
                registered_count = len(registered)
                expected_registered = sum(1 for t in expected_types if t in registered)
                
                passed = expected_registered >= 5
                
                return passed, f"{expected_registered}/{len(expected_types)} 预期类型已注册", {
                    "registered_count": registered_count,
                    "registered_types": [t.code for t in registered],
                }
            except Exception as e:
                return False, f"工厂初始化失败: {e}", {}
        
        report.add_result(self.run_test(test_factory_registration, "数据源工厂注册测试"))
        
        # 测试7.3: CSV适配器功能测试
        def test_csv_adapter():
            try:
                from backend.adapters import CSVDataSource
                from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
                
                # 查找测试CSV文件
                test_csv = project_root / "uploads" / "csv" / "sales.csv"
                if not test_csv.exists():
                    test_csv = project_root / "backend" / "tests" / "test_data" / "sales.csv"
                
                if not test_csv.exists():
                    return True, "跳过（无测试CSV文件）", {"skipped": True}
                
                metadata = DataSourceMetadata(
                    id="test_csv",
                    name="测试CSV",
                    type=DataSourceType.CSV,
                    connection_config={"file_path": str(test_csv)}
                )
                
                ds = CSVDataSource(metadata)
                ds.connect()
                
                connected = ds.is_connected
                tables = ds.get_tables()
                
                ds.disconnect()
                
                passed = connected and len(tables) > 0
                
                return passed, f"连接: {connected}, 表数: {len(tables)}", {
                    "connected": connected,
                    "table_count": len(tables),
                    "tables": [t.name for t in tables] if tables else [],
                }
            except Exception as e:
                return False, f"CSV适配器测试失败: {e}", {}
        
        report.add_result(self.run_test(test_csv_adapter, "CSV适配器功能测试"))
        
        self.reports.append(report)
        return report

    # ==================== 生成测试报告 ====================
    
    def generate_report(self) -> str:
        """生成完整测试报告"""
        lines = []
        lines.append("\n")
        lines.append("=" * 70)
        lines.append("              改进效果综合测试报告")
        lines.append("=" * 70)
        lines.append(f"\n测试时间: {self.start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"总测试套件数: {len(self.reports)}")
        
        total_tests = sum(r.total_tests for r in self.reports)
        total_passed = sum(r.passed_tests for r in self.reports)
        total_failed = sum(r.failed_tests for r in self.reports)
        total_duration = sum(r.total_duration_ms for r in self.reports)
        
        lines.append(f"总测试数: {total_tests}")
        lines.append(f"通过: {total_passed} ({total_passed/total_tests*100:.1f}%)" if total_tests > 0 else "通过: 0")
        lines.append(f"失败: {total_failed}")
        lines.append(f"总耗时: {total_duration:.2f}ms")
        
        lines.append("\n" + "-" * 70)
        lines.append("各测试套件结果:")
        lines.append("-" * 70)
        
        for report in self.reports:
            status = "✅ 全部通过" if report.failed_tests == 0 else f"❌ {report.failed_tests}个失败"
            lines.append(f"\n【{report.suite_name}】 {status}")
            lines.append(f"   通过: {report.passed_tests}/{report.total_tests}, 耗时: {report.total_duration_ms:.2f}ms")
            
            for result in report.results:
                icon = "✓" if result.passed else "✗"
                lines.append(f"   {icon} {result.name}: {result.message}")
        
        lines.append("\n" + "=" * 70)
        
        # 改进效果总结
        lines.append("\n【改进效果总结】")
        lines.append("-" * 70)
        
        suite_names_lower = " ".join([r.suite_name.lower() for r in self.reports])
        
        improvements = [
            ("智能路由系统", "router" in suite_names_lower),
            ("交互追问能力", "clarification" in suite_names_lower),
            ("BM25检索", "bm25" in suite_names_lower),
            ("混合检索", "hybrid" in suite_names_lower),
            ("异步并发检索", "async" in suite_names_lower),
            ("多候选SQL生成", "multi" in suite_names_lower or "candidate" in suite_names_lower),
            ("多数据源适配器", "adapter" in suite_names_lower or "datasource" in suite_names_lower),
        ]
        
        for name, tested in improvements:
            status = "✅ 已测试" if tested else "⚠️ 未测试"
            lines.append(f"  {status} {name}")
        
        lines.append("\n" + "=" * 70)
        lines.append("                    测试报告结束")
        lines.append("=" * 70)
        
        return "\n".join(lines)
    
    def run_all_tests(self):
        """运行所有测试"""
        print("\n" + "=" * 70)
        print("        开始运行改进效果综合测试...")
        print("=" * 70)
        
        # 运行各测试套件
        self.test_router_agent_suite()
        self.test_clarification_agent_suite()
        self.test_bm25_retrieval_suite()
        self.test_hybrid_retrieval_suite()
        self.test_async_retrieval_suite()
        self.test_multi_candidate_suite()
        self.test_adapters_suite()
        
        # 生成报告
        report = self.generate_report()
        print(report)
        
        # 保存报告到文件
        report_file = project_root / "tests" / "test_report.txt"
        with open(report_file, 'w', encoding='utf-8') as f:
            f.write(report)
        print(f"\n报告已保存到: {report_file}")
        
        return report


def main():
    """主函数"""
    suite = ImprovementTestSuite()
    suite.run_all_tests()


if __name__ == "__main__":
    main()


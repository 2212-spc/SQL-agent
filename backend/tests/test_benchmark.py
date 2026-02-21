"""
自动化基准测试套件
"""
import requests
import json
import time
import csv
import io
from pathlib import Path
from typing import List, Dict, Any, Callable

BASE_URL = "http://localhost:8000"
BENCHMARK_FILE = Path(__file__).parent / "test_data" / "sales_benchmark.csv"

# ==================== 测试用例定义 ====================

class TestCase:
    def __init__(self, id: str, name: str, question: str, 
                 check_json: Callable[[Dict], bool],
                 check_csv: Callable[[str], bool]):
        self.id = id
        self.name = name
        self.question = question
        self.check_json = check_json
        self.check_csv = check_csv

# 断言函数库
def assert_json_rows(min_rows: int):
    return lambda res: len(res.get("data", {}).get("data", [])) >= min_rows

def assert_value_match(col: str, val: Any, row_idx: int = 0):
    def _check(res):
        rows = res.get("data", {}).get("data", [])
        if not rows or len(rows) <= row_idx: return False
        return str(rows[row_idx].get(col)) == str(val)
    return _check

def assert_csv_header(required_cols: List[str]):
    def _check(content):
        if not content: return False
        reader = csv.reader(io.StringIO(content))
        header = next(reader, [])
        # 清洗BOM
        header = [h.lstrip('\ufeff') for h in header]
        return all(col in header for col in required_cols)
    return _check

def assert_data_contains(keyword: str):
    def _check(content):
        return keyword in content
    return _check

# 测试用例集
TEST_CASES = [
    TestCase(
        id="C1",
        name="基础聚合+排序",
        question="统计2024年各城市的总销售额，按金额从高到低排序，取前5名",
        check_json=lambda r: len(r.get("data", {}).get("data", [])) == 5,
        check_csv=assert_csv_header(["city", "total_amount"])
    ),
    TestCase(
        id="C2",
        name="桩数据验证",
        question="查询2024-01-01当天的所有订单详情",
        check_json=assert_value_match("total_amount", "5999.0"), # 对应生成脚本里的桩数据
        check_csv=assert_data_contains("ORD-20240101-0001")
    ),
    TestCase(
        id="C3",
        name="TopN验证",
        question="找出销量最高的产品名称和销量",
        check_json=assert_value_match("product_name", "TestItem_999"), # 对应桩数据
        check_csv=assert_csv_header(["product_name", "quantity"])
    ),
    TestCase(
        id="C4",
        name="特殊字符导出",
        question="列出所有备注中包含'加急'或'包装'的订单",
        check_json=assert_json_rows(1),
        check_csv=assert_data_contains("加急")
    ),
    TestCase(
        id="C5",
        name="空值处理",
        question="统计各客户来源的订单数量，包含来源为空的",
        check_json=assert_json_rows(2),
        check_csv=assert_csv_header(["source", "count"])
    )
]

# ==================== 测试执行器 ====================

class BenchmarkRunner:
    def __init__(self):
        self.datasource_id = None
        self.chat_id = None
        self.results = []

    def setup(self):
        print(f"Uploading benchmark file: {BENCHMARK_FILE}...")
        with open(BENCHMARK_FILE, "rb") as f:
            resp = requests.post(f"{BASE_URL}/api/upload/csv", files={"file": ("sales_benchmark.csv", f, "text/csv")})
            if resp.status_code != 200:
                raise Exception(f"Upload failed: {resp.text}")
            self.datasource_id = resp.json()["datasource_id"]
            print(f"Datasource ID: {self.datasource_id}")

        print("Creating chat session...")
        resp = requests.post(f"{BASE_URL}/api/chat/start", json={"datasource_id": self.datasource_id, "chat_title": "Benchmark"})
        self.chat_id = resp.json()["chat_id"]
        print(f"Chat ID: {self.chat_id}")

    def run_case(self, case: TestCase):
        print(f"\nRunning Case [{case.id}] {case.name}...")
        start_time = time.time()
        
        try:
            # 1. Ask & Extract (JSON)
            # 使用 extract 接口直接获取结构化数据
            print(f"  Question: {case.question}")
            resp = requests.post(
                f"{BASE_URL}/api/chat/extract/{self.chat_id}", 
                json={"question": case.question, "format": "json"},
                timeout=60
            )
            
            duration = time.time() - start_time
            
            if resp.status_code != 200:
                self._record_result(case, False, duration, f"HTTP {resp.status_code}: {resp.text}")
                return

            result_json = resp.json()

            # Debug: print the actual response structure
            import json as json_module
            print(f"  DEBUG: Response = {json_module.dumps(result_json, indent=2, default=str)[:500]}")

            if not result_json.get("success"):
                self._record_result(case, False, duration, f"Agent Error: {result_json.get('error')}")
                return

            # JSON Assertion
            try:
                if not case.check_json(result_json):
                    self._record_result(case, False, duration, "JSON Assertion Failed")
                    return
            except Exception as e:
                self._record_result(case, False, duration, f"JSON Check Error: {e}")
                return

            # 2. Download (CSV)
            resp_csv = requests.get(
                f"{BASE_URL}/api/chat/extract/{self.chat_id}/download", 
                params={"question": case.question, "format": "csv"}
            )
            csv_content = resp_csv.content.decode("utf-8-sig") # 假设默认是 utf-8-sig
            
            # CSV Assertion
            try:
                if not case.check_csv(csv_content):
                    self._record_result(case, False, duration, "CSV Assertion Failed")
                    return
            except Exception as e:
                self._record_result(case, False, duration, f"CSV Check Error: {e}")
                return

            self._record_result(case, True, duration)

        except Exception as e:
            self._record_result(case, False, time.time() - start_time, str(e))

    def _record_result(self, case, success, duration, error=None):
        status = "PASS" if success else "FAIL"
        print(f"  Result: {status} ({duration:.2f}s)")
        if error:
            print(f"  Error: {error}")
        
        self.results.append({
            "id": case.id,
            "name": case.name,
            "success": success,
            "duration": duration,
            "error": error
        })

    def print_report(self):
        print("\n" + "="*50)
        print("BENCHMARK REPORT")
        print("="*50)
        print(f"{'ID':<5} {'Name':<20} {'Status':<10} {'Time':<10} {'Error'}")
        print("-" * 60)
        success_count = 0
        for r in self.results:
            status = "PASS" if r['success'] else "FAIL"
            if r['success']: success_count += 1
            print(f"{r['id']:<5} {r['name']:<20} {status:<10} {r['duration']:.2f}s     {r['error'] or ''}")
        print("-" * 60)
        print(f"Total: {success_count}/{len(self.results)} Passed")

if __name__ == "__main__":
    runner = BenchmarkRunner()
    try:
        runner.setup()
        for case in TEST_CASES:
            runner.run_case(case)
    except Exception as e:
        print(f"Fatal Error: {e}")
    finally:
        runner.print_report()

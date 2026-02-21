"""
Golden 测试：数值一致 + 与标准答案对比

- 使用与 run_quick_tests 相同的确定性测试数据
- 在本地用 Python 算出标准答案（golden），再与 Agent 返回结果做 diff/相等判断
- 确保「销售总额」等数值与手工/标准一致，SQL 语义正确

Usage: python backend/tests/run_golden_tests.py
(Use conda env: conda activate sqlbot)
"""
import os
import sys
import asyncio
import tempfile
import sqlite3
import csv
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Any, List, Tuple, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except Exception:
    pass

os.environ.setdefault("OPENAI_API_KEY", "test-key")

# ---------- 与 run_quick_tests 一致的数据生成 ----------

def create_orders_csv(tmp_path: Path) -> Path:
    """Orders with 2023-2024 data (deterministic)."""
    f = tmp_path / "orders.csv"
    base = datetime(2023, 1, 1)
    rows = []
    for i in range(1, 51):
        d = base + timedelta(days=i * 5)
        rows.append({
            "order_id": i, "customer_id": (i % 10) + 1, "product_id": (i % 5) + 1,
            "amount": round(100 + (i % 50) * 20, 2), "quantity": (i % 4) + 1,
            "order_date": d.strftime("%Y-%m-%d"), "region": ["North", "South", "East", "West"][i % 4],
        })
    with open(f, "w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    return f


def create_sqlite_db(tmp_path: Path) -> Path:
    """Customers + products for cross-source."""
    db = tmp_path / "test.db"
    conn = sqlite3.connect(str(db))
    cur = conn.cursor()
    cur.execute("""CREATE TABLE customers (id INT PRIMARY KEY, name TEXT, city TEXT)""")
    cur.executemany("INSERT INTO customers VALUES (?, ?, ?)",
        [(i, f"Customer_{i}", ["Beijing", "Shanghai", "Guangzhou", "Shenzhen"][i % 4]) for i in range(1, 11)])
    cur.execute("""CREATE TABLE products (id INT PRIMARY KEY, name TEXT, category TEXT)""")
    cur.executemany("INSERT INTO products VALUES (?, ?, ?)",
        [(1, "Laptop", "Elec"), (2, "Mouse", "Elec"), (3, "Chair", "Furn"), (4, "Desk", "Furn"), (5, "Pen", "Stat")])
    conn.commit()
    conn.close()
    return db


# ---------- 从同一份数据计算 Golden 标准答案 ----------

def compute_golden_from_orders(csv_path: Path) -> Dict[str, Any]:
    """从 orders.csv 用 Python 算出标准答案，用于与 Agent 结果对比。"""
    rows = []
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            r["amount"] = float(r["amount"])
            r["quantity"] = int(r["quantity"])
            rows.append(r)

    total_sales = sum(r["amount"] for r in rows)
    order_count = len(rows)

    # 2024 年：当前数据 i*5 最大 250 天，都在 2023，故 2024 为 0
    rows_2024 = [r for r in rows if r["order_date"].startswith("2024")]
    total_2024 = sum(r["amount"] for r in rows_2024)
    count_2024 = len(rows_2024)

    # 2023 年 3 月～6 月（含 2023-03-01 至 2023-06-30）
    count_2023_3_6 = len([r for r in rows if "2023-03-01" <= r["order_date"] <= "2023-06-30"])

    # 按地区汇总
    by_region: Dict[str, float] = {}
    for r in rows:
        reg = r["region"]
        by_region[reg] = by_region.get(reg, 0) + r["amount"]
    region_totals = sorted(by_region.items())

    # 金额最高的 5 笔（按 amount 降序取前 5）
    sorted_by_amount = sorted(rows, key=lambda x: -x["amount"])
    top5_amounts = [r["amount"] for r in sorted_by_amount[:5]]
    top5_order_ids = [r["order_id"] for r in sorted_by_amount[:5]]

    # 2030 年：无数据
    rows_2030 = [r for r in rows if r["order_date"].startswith("2030")]
    count_2030 = len(rows_2030)

    return {
        "total_sales": round(total_sales, 2),
        "order_count": order_count,
        "total_2024": round(total_2024, 2),
        "count_2024": count_2024,
        "count_2023_3_6": count_2023_3_6,
        "region_totals": region_totals,
        "top5_amounts": top5_amounts,
        "top5_order_ids": top5_order_ids,
        "count_2030": count_2030,
    }


def _num(x: Any) -> Optional[float]:
    """从 Agent 返回的单元格解析数值。"""
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    try:
        return float(str(x).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def _assert_near(actual: Any, expected: float, tol: float = 0.02) -> Tuple[bool, str]:
    """数值接近判定（允许少量浮点或舍入误差）。"""
    a = _num(actual)
    if a is None:
        return False, f"cannot parse number: {actual!r}"
    if abs(a - expected) <= tol:
        return True, f"ok {a} ~ {expected}"
    return False, f"expected ~{expected}, got {a}"


def _first_cell(result: Dict, row_idx: int = 0, col_idx: int = 0) -> Any:
    """取 result 中 query_result_data.data 的指定格子。支持 data 为 list of list 或 list of dict。"""
    qrd = result.get("query_result_data") or {}
    data = qrd.get("data") or []
    columns = qrd.get("columns") or []
    if not data or row_idx >= len(data):
        return None
    row = data[row_idx]
    if isinstance(row, dict):
        vals = list(row.values())
        if col_idx < len(vals):
            return vals[col_idx]
        return None
    if not row or col_idx >= len(row):
        return None
    return row[col_idx]


def _first_numeric_in_row(result: Dict, row_idx: int = 0) -> Optional[float]:
    """取 result 第一行中第一个可解析为数值的单元格（兼容列顺序不固定）。"""
    qrd = result.get("query_result_data") or {}
    data = qrd.get("data") or []
    if not data or row_idx >= len(data):
        return None
    row = data[row_idx]
    if isinstance(row, dict):
        for v in row.values():
            n = _num(v)
            if n is not None:
                return n
        return None
    for cell in row:
        n = _num(cell)
        if n is not None:
            return n
    return None


# ---------- Golden 用例：问题 + 标准答案判定 ----------

def golden_check_total_sales(result: Dict, golden: Dict) -> Tuple[bool, str]:
    """销售总额：与 golden 总和对齐。"""
    if not result.get("success"):
        return False, f"agent failed: {result.get('error', '')[:80]}"
    val = _first_numeric_in_row(result, 0)
    if val is None:
        qrd = result.get("query_result_data") or {}
        data = qrd.get("data") or []
        return False, f"no numeric in first row (rows={len(data)}, expected ~{golden['total_sales']})"
    ok, msg = _assert_near(val, golden["total_sales"], tol=1.0)
    return ok, msg


def golden_check_region_totals(result: Dict, golden: Dict) -> Tuple[bool, str]:
    """按地区统计订单总金额：行数=4，且各地区金额与 golden 一致（顺序可能不同）。"""
    if not result.get("success"):
        return False, f"agent failed: {result.get('error', '')[:80]}"
    qrd = result.get("query_result_data") or {}
    data = qrd.get("data") or []
    if len(data) != 4:
        return False, f"expected 4 rows (regions), got {len(data)}"
    expected_by_region = dict(golden["region_totals"])
    for row in data:
        if isinstance(row, dict):
            items = list(row.items())
        else:
            items = list(enumerate(row))
        region, total = None, None
        for k, v in items:
            if isinstance(v, str) and v in expected_by_region:
                region = v
            n = _num(v)
            if n is not None:
                total = n
        if region is None or total is None:
            continue
        exp = expected_by_region.get(region)
        if exp is not None and abs(total - exp) > 1.0:
            return False, f"region {region}: expected ~{exp}, got {total}"
    return True, "4 regions, totals match"


def golden_check_top5(result: Dict, golden: Dict) -> Tuple[bool, str]:
    """金额最高的 5 笔：恰好 5 行，且最大金额与 golden 一致。"""
    if not result.get("success"):
        return False, f"agent failed: {result.get('error', '')[:80]}"
    data = (result.get("query_result_data") or {}).get("data") or []
    if len(data) != 5:
        return False, f"expected 5 rows, got {len(data)}"
    first_amount = _first_numeric_in_row(result, 0)
    expected_max = golden["top5_amounts"][0]
    if first_amount is None:
        return False, "could not parse top amount from first row"
    if abs(first_amount - expected_max) > 1.0:
        return False, f"top amount expected ~{expected_max}, got {first_amount}"
    return True, f"top5 count and max amount ok ({first_amount})"


def golden_check_2024(result: Dict, golden: Dict) -> Tuple[bool, str]:
    """2024年订单总金额：当前数据 2024 为 0，应返回 0 或极小数。"""
    if not result.get("success"):
        return False, f"agent failed: {result.get('error', '')[:80]}"
    val = _first_numeric_in_row(result, 0)
    expected = golden["total_2024"]  # 0
    if val is None:
        return False, f"no numeric in first row (expected {expected})"
    ok, msg = _assert_near(val, expected, tol=0.01)
    return ok, msg


def golden_check_2023_3_6_count(result: Dict, golden: Dict) -> Tuple[bool, str]:
    """2023年3月到6月订单数量：行数 1，数值与 golden count 一致。"""
    if not result.get("success"):
        return False, f"agent failed: {result.get('error', '')[:80]}"
    n = _first_numeric_in_row(result, 0)
    expected = golden["count_2023_3_6"]
    if n is None:
        return False, f"cannot parse count from first row (expected {expected})"
    if int(n) != expected:
        return False, f"expected count {expected}, got {int(n)}"
    return True, f"count {int(n)} ok"


def golden_check_empty_2030(result: Dict, golden: Dict) -> Tuple[bool, str]:
    """2030年订单：应 0 行或明确无数据。"""
    if golden["count_2030"] != 0:
        return False, "golden data error: 2030 should have 0 rows"
    data = (result.get("query_result_data") or {}).get("data") or []
    if result.get("success") and len(data) == 0:
        return True, "0 rows as expected"
    if result.get("success") and len(data) > 0:
        return False, f"expected 0 rows for 2030, got {len(data)}"
    err = str(result.get("error", ""))
    if "0" in err or "empty" in err.lower() or "无" in err or "没有" in err:
        return True, "failed with empty/no-data message"
    return False, f"expected 0 rows or empty message, got: success={result.get('success')}, rows={len(data)}"


def golden_check_sql_contains(result: Dict, golden: Dict, keywords: List[str]) -> Tuple[bool, str]:
    """检查 last_sql 是否包含给定关键词（语义正确性辅助）。"""
    if not result.get("success"):
        return False, f"agent failed: {result.get('error', '')[:80]}"
    sql = (result.get("last_sql") or "").upper()
    missing = [k for k in keywords if k.upper() not in sql]
    if missing:
        return False, f"SQL missing: {missing}"
    return True, f"SQL contains {keywords}"


# ---------- 主流程 ----------

GOLDEN_CASES = [
    ("Golden: total sales", "销售总额是多少", False, golden_check_total_sales),
    ("Golden: by region", "按地区统计订单总金额", False, golden_check_region_totals),
    ("Golden: top 5", "金额最高的5笔订单", False, golden_check_top5),
    ("Golden: 2024 total", "2024年的订单总金额", False, golden_check_2024),
    ("Golden: 2023 Mar-Jun count", "2023年3月到6月之间的订单数量", False, golden_check_2023_3_6_count),
    ("Golden: empty 2030", "2030年的订单", False, golden_check_empty_2030),
    ("Golden: SQL has GROUP BY", "按地区统计订单总金额", False,
     lambda r, g: golden_check_sql_contains(r, g, ["GROUP BY", "SUM"])),
]


async def run_golden_tests():
    from backend.agents.sqlbot_agent import SQLBotAgent
    from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
    from backend.adapters.csv_datasource import CSVDataSource
    from backend.adapters.sql_datasource import SQLDataSource
    from backend.agents.tools.datasource_manager import datasource_manager
    from backend.agents.tools.cross_source_tools import close_unified_engine

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        orders_path = create_orders_csv(tmp)
        sqlite_path = create_sqlite_db(tmp)

        golden = compute_golden_from_orders(orders_path)

        m1 = DataSourceMetadata(id=1, name="Orders CSV", type=DataSourceType.CSV,
            connection_config={"file_path": str(orders_path)})
        m2 = DataSourceMetadata(id=2, name="DB", type=DataSourceType.SQLITE,
            connection_config={"database_path": str(sqlite_path)})
        ds1 = CSVDataSource(m1)
        ds2 = SQLDataSource(m2)
        ds1.connect()
        ds2.connect()
        datasource_manager.set_datasource_handler(1, ds1)
        datasource_manager.set_datasource_handler(2, ds2)

        agent = SQLBotAgent(verbose=False)
        passed = 0

        try:
            for name, question, cross_source, check_fn in GOLDEN_CASES:
                try:
                    result = await agent.run(
                        datasource_id=1,
                        question=question,
                        max_retries=3,
                        selected_datasource_ids=[1, 2] if cross_source else None,
                    )
                    ok, detail = check_fn(result, golden)
                    status = "[OK]" if ok else "[FAIL]"
                    if ok:
                        passed += 1
                    print(f"  {status} {name}: {detail}")
                except Exception as e:
                    print(f"  [FAIL] {name}: {e}")
        finally:
            ds1.disconnect()
            ds2.disconnect()
            close_unified_engine()
            datasource_manager.clear_datasource_cache()

        total = len(GOLDEN_CASES)
        print(f"\nGolden result: {passed}/{total} passed (numerical + SQL semantics)")
        return passed == total


if __name__ == "__main__":
    if os.environ.get("OPENAI_API_KEY", "").strip() in ("", "test-key"):
        print("[WARN] OPENAI_API_KEY not set\n")
    print("Running GOLDEN tests (value equality + expected results)...\n")
    ok = asyncio.run(run_golden_tests())
    sys.exit(0 if ok else 1)

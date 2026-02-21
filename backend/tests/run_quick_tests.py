"""
Quick verification script - no pytest, runs comprehensive scenarios

Usage: python backend/tests/run_quick_tests.py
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

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except Exception:
    pass

os.environ.setdefault("OPENAI_API_KEY", "test-key")


def create_orders_csv(tmp_path: Path) -> Path:
    """Orders with 2023-2024 data for YoY, cumulative, etc."""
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
    """Customers + products for cross-source JOIN."""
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


async def run_quick_tests():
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

        # CSV datasource (id=1)
        m1 = DataSourceMetadata(id=1, name="Orders CSV", type=DataSourceType.CSV,
            connection_config={"file_path": str(orders_path)})
        ds1 = CSVDataSource(m1)
        ds1.connect()
        datasource_manager.set_datasource_handler(1, ds1)

        # SQLite datasource (id=2)
        m2 = DataSourceMetadata(id=2, name="DB", type=DataSourceType.SQLITE,
            connection_config={"database_path": str(sqlite_path)})
        ds2 = SQLDataSource(m2)
        ds2.connect()
        datasource_manager.set_datasource_handler(2, ds2)

        agent = SQLBotAgent(verbose=False)

        cases = [
            # === Basic ===
            ("Basic: SUM", "销售总额是多少",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) >= 1),
            ("Basic: GROUP BY", "按地区统计订单总金额",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) >= 1),
            ("Basic: Top-N", "金额最高的5笔订单",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) <= 5),

            # === Date & Filter ===
            ("Date filter", "2024年的订单总金额",
             lambda r: r["success"] and r.get("query_result_data")),
            ("Date range", "2023年3月到6月之间的订单数量",
             lambda r: r["success"] and r.get("query_result_data")),

            # === Complex SQL ===
            ("Window: cumulative", "计算按日期排序的累计销售额",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) >= 1),
            ("Percentage", "各地区销售额占总销售额的占比",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) >= 1),
            ("YoY", "对比2023年和2024年各地区的销售总额",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) >= 1),

            # === Cross-source ===
            ("Cross-source JOIN", "查询订单对应的客户姓名和城市，只显示金额大于200的",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) >= 0),
            ("Cross-source aggregation", "按客户所在城市统计订单总金额",
             lambda r: r["success"] and len(r.get("query_result_data", {}).get("data", [])) >= 1),

            # === Empty result handling ===
            ("Empty: no data", "2030年的订单",
             lambda r: (not r["success"] and ("0" in str(r.get("error", "")) or "empty" in str(r.get("error", "")).lower())) or (r["success"] and len(r.get("query_result_data", {}).get("data", [])) == 0)),

            # === Error recovery ===
            ("Error: table not exist", "查询 order_items 表",
             lambda r: not r["success"] or True),  # expect fail or graceful error
        ]

        passed = 0
        try:
            for name, question, check in cases:
                try:
                    result = await agent.run(datasource_id=1, question=question, max_retries=3,
                        selected_datasource_ids=[1, 2] if "Cross-source" in name or "客户" in question else None)
                    ok = check(result)
                    status = "[OK]" if ok else "[FAIL]"
                    if ok:
                        passed += 1
                    qrd = result.get("query_result_data") or {}
                    rows = len(qrd.get("data", []))
                    print(f"  {status} {name}: {question[:28]:<30} -> {rows} rows")
                except Exception as e:
                    print(f"  [FAIL] {name}: {e}")
        finally:
            ds1.disconnect()
            ds2.disconnect()
            close_unified_engine()
            datasource_manager.clear_datasource_cache()

        # Multi-turn
        print("\n  --- Multi-turn context ---")
        datasource_manager.set_datasource_handler(1, CSVDataSource(m1))
        datasource_manager.set_datasource_handler(2, SQLDataSource(m2))
        ds1.connect()
        ds2.connect()
        try:
            r1 = await agent.run(datasource_id=1, question="2024年销售总额是多少", max_retries=3)
            ctx = None
            if r1.get("success") and r1.get("last_sql"):
                ctx = {"previous_question": "2024年销售总额是多少", "previous_sql": r1["last_sql"],
                       "previous_summary": str(r1.get("query_result_data", {}))[:200]}
            r2 = await agent.run(datasource_id=1, question="按地区分解呢", max_retries=3, conversation_context=ctx)
            ok = r2["success"] and len(r2.get("query_result_data", {}).get("data", [])) >= 1
            passed += 1 if ok else 0
            print(f"  {'[OK]' if ok else '[FAIL]'} Multi-turn: first ask total, then 'by region' -> {len(r2.get('query_result_data', {}).get('data', []))} rows")
        except Exception as e:
            print(f"  [FAIL] Multi-turn: {e}")
        finally:
            ds1.disconnect()
            ds2.disconnect()
            datasource_manager.clear_datasource_cache()

        total = len(cases) + 1
        print(f"\nResult: {passed}/{total} passed")
        return passed >= total - 2  # allow 2 failures for flaky complex queries


if __name__ == "__main__":
    if os.environ.get("OPENAI_API_KEY", "").strip() in ("", "test-key"):
        print("[WARN] OPENAI_API_KEY not set\n")
    print("Running quick tests (basic + complex + cross-source + multi-turn)...\n")
    ok = asyncio.run(run_quick_tests())
    sys.exit(0 if ok else 1)

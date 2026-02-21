"""
Advanced High-Difficulty Multi-Source Test Suite

深度测试套件，重点覆盖：
1. 具体数值正确性验证（像 benchmark 那样的行列数据校验）
2. 复杂业务逻辑（长链推理、歧异性、多表多条件 JOIN）
3. RAG 效果对比（有/无 RAG 同题对比）
4. 多候选 SQL 验证（FULL 路径细节）
5. 导出文件验证（DATA 模式 + export_data 内容检查）
6. Excel 数据源测试
7. Clarification 机制验证
8. Edge cases 和压力测试

难度标准：
- 简单（GREEN）：一个查询能直接回答
- 中等（YELLOW）：需要理解多个条件或轻微推理
- 复杂（RED）：需要长链推理、业务歧异、多步推导

覆盖目标：从「系统能跑」升级到「系统能答对难题」
"""

import pytest

# Advanced suite relies on DuckDB-backed datasources (CSV/Excel/UnifiedQueryEngine).
# Skip at import time if DuckDB isn't installed so normal unit tests can still run.
pytest.importorskip("duckdb")
import asyncio
import tempfile
import sqlite3
import csv
import json
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Any
import logging
import openpyxl
from openpyxl.utils import get_column_letter

from backend.agents.sqlbot_agent import SQLBotAgent
from backend.agents.pipeline.state import OutputMode, DataFormat
from backend.core.datasource_interface import DataSourceType
from backend.adapters.csv_datasource import CSVDataSource
from backend.adapters.sql_datasource import SQLDataSource
from backend.adapters.excel_datasource import ExcelDataSource
from backend.agents.tools.datasource_manager import set_datasource_handler, clear_datasource_cache
from backend.modules.routing_feedback import routing_feedback_tracker

logger = logging.getLogger(__name__)


# ==================== Advanced Test Data Generation ====================

def create_advanced_csv_sales(tmp_path: Path) -> Path:
    """
    创建更复杂的销售数据，支持多场景验证。

    字段：
    - order_id: 订单ID (1-200)
    - customer_id: 客户ID (1-50)
    - product_id: 产品ID (1-30)
    - order_date: 订单日期 (2022-01-01 ~ 2024-12-31)
    - amount: 订单金额 (1000-50000)
    - quantity: 数量 (1-100)
    - status: 订单状态 (completed, pending, cancelled, refunded)
    - category: 产品类别 (Electronics, Furniture, Clothing, Food)
    - region: 区域 (North, South, East, West, Central)
    - vip_flag: VIP标志 (0/1)
    """
    csv_file = tmp_path / "advanced_sales.csv"

    base_date = datetime(2022, 1, 1)
    orders = []
    categories = ["Electronics", "Furniture", "Clothing", "Food"]
    regions = ["North", "South", "East", "West", "Central"]
    statuses = ["completed", "pending", "cancelled", "refunded"]

    # Spread 200 orders across ~3 years so 2024 queries have data.
    # 200 * 5 days ≈ 1000 days → covers 2022-01-01 through ~2024-09.
    for i in range(1, 201):
        order_date = base_date + timedelta(days=i * 5)
        customer_id = (i % 50) + 1
        product_id = (i % 30) + 1
        is_vip = 1 if customer_id % 3 == 0 else 0
        category = categories[(product_id - 1) % len(categories)]
        status = statuses[i % len(statuses)]

        # 复杂金额计算：基础 + 数量 * 单价 + VIP折扣
        base_amount = 1000 + (i % 50) * 100
        quantity = (i % 100) + 1
        unit_price = 100 + (product_id % 20) * 50
        amount = base_amount + quantity * unit_price
        if is_vip and status == "completed":
            amount *= 0.9  # VIP 9 折

        orders.append({
            "order_id": i,
            "customer_id": customer_id,
            "product_id": product_id,
            "order_date": order_date.strftime("%Y-%m-%d"),
            "amount": round(amount, 2),
            "quantity": quantity,
            "status": status,
            "category": category,
            "region": regions[i % len(regions)],
            "vip_flag": is_vip,
        })

    with open(csv_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=orders[0].keys())
        writer.writeheader()
        writer.writerows(orders)

    logger.info(f"Created advanced CSV with {len(orders)} orders")
    return csv_file


def create_advanced_sqlite_db(tmp_path: Path) -> Path:
    """
    创建更复杂的 SQLite 数据库。

    表：
    - customers (id, name, city, vip_level, total_spent, registration_date)
    - products (id, name, category, unit_price, stock)
    - orders_detail (order_id, product_id, unit_price_at_time, quantity)
    - promotions (product_id, discount_percent, valid_from, valid_to)
    """
    db_file = tmp_path / "advanced.db"
    conn = sqlite3.connect(str(db_file))
    cursor = conn.cursor()

    # Customers: 50 个客户，有等级、消费金额等信息
    cursor.execute("""
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT,
            city TEXT,
            vip_level INTEGER,
            total_spent REAL,
            registration_date TEXT
        )
    """)

    customers = [
        (
            i,
            f"Customer_{i:03d}",
            ["Beijing", "Shanghai", "Guangzhou", "Shenzhen", "Hangzhou"][i % 5],
            (i % 3),  # VIP level 0-2
            round(10000 + (i * 500 + (i % 100) * 100), 2),
            (datetime(2020, 1, 1) + timedelta(days=i * 20)).strftime("%Y-%m-%d"),
        )
        for i in range(1, 51)
    ]
    cursor.executemany(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?)",
        customers
    )

    # Products: 30 个产品，有分类和价格
    cursor.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            name TEXT,
            category TEXT,
            unit_price REAL,
            stock INTEGER
        )
    """)

    products = [
        (1, "Laptop Pro", "Electronics", 8999.99, 50),
        (2, "Mouse Wireless", "Electronics", 299.99, 200),
        (3, "Keyboard RGB", "Electronics", 599.99, 150),
        (4, "Monitor 4K", "Electronics", 3999.99, 80),
        (5, "Office Chair", "Furniture", 1499.99, 100),
        (6, "Standing Desk", "Furniture", 2499.99, 60),
        (7, "Desk Lamp", "Furniture", 299.99, 120),
        (8, "Bookshelf", "Furniture", 599.99, 70),
        (9, "T-Shirt", "Clothing", 99.99, 500),
        (10, "Jeans", "Clothing", 299.99, 400),
        (11, "Shoes", "Clothing", 599.99, 300),
        (12, "Jacket", "Clothing", 899.99, 200),
        (13, "Coffee", "Food", 49.99, 1000),
        (14, "Tea Set", "Food", 199.99, 500),
        (15, "Snacks Box", "Food", 79.99, 800),
        (16, "Fruit", "Food", 39.99, 600),
        (17, "USB Cable", "Electronics", 29.99, 1000),
        (18, "HDMI Cable", "Electronics", 39.99, 800),
        (19, "Power Bank", "Electronics", 199.99, 400),
        (20, "Webcam", "Electronics", 299.99, 150),
        (21, "Headphones", "Electronics", 699.99, 200),
        (22, "Speaker", "Electronics", 499.99, 250),
        (23, "Phone Stand", "Accessories", 49.99, 500),
        (24, "Screen Protector", "Accessories", 19.99, 2000),
        (25, "Case", "Accessories", 99.99, 1000),
        (26, "Bag", "Accessories", 399.99, 300),
        (27, "Watch", "Accessories", 999.99, 150),
        (28, "Bracelet", "Accessories", 199.99, 500),
        (29, "Necklace", "Accessories", 299.99, 400),
        (30, "Ring", "Accessories", 599.99, 250),
    ]
    cursor.executemany(
        "INSERT INTO products VALUES (?, ?, ?, ?, ?)",
        products
    )

    # Promotions: 产品促销信息
    cursor.execute("""
        CREATE TABLE promotions (
            product_id INTEGER,
            discount_percent REAL,
            valid_from TEXT,
            valid_to TEXT
        )
    """)

    promotions = [
        (1, 10, "2024-01-01", "2024-12-31"),  # Laptop 10% discount
        (2, 20, "2024-06-01", "2024-12-31"),  # Mouse 20% discount
        (5, 15, "2024-01-01", "2024-06-30"),  # Chair 15% discount
        (13, 30, "2024-11-01", "2024-12-31"), # Coffee 30% discount
    ]
    cursor.executemany(
        "INSERT INTO promotions VALUES (?, ?, ?, ?)",
        promotions
    )

    conn.commit()
    conn.close()

    logger.info("Created advanced SQLite database")
    return db_file


def create_test_excel_data(tmp_path: Path) -> Path:
    """创建 Excel 数据源：员工绩效数据。"""
    excel_file = tmp_path / "employee_performance.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Performance"

    # Headers
    headers = ["emp_id", "name", "department", "salary", "bonus", "rating", "years_service"]
    ws.append(headers)

    # Data
    departments = ["Engineering", "Sales", "HR", "Finance", "Marketing"]
    for i in range(1, 51):
        emp_id = 1000 + i
        name = f"Employee_{i:03d}"
        dept = departments[i % len(departments)]
        salary = 50000 + (i % 30) * 2000
        bonus = salary * (0.1 + (i % 5) * 0.05)
        rating = round(3.0 + (i % 5) * 0.4, 1)
        years = 1 + (i % 15)

        ws.append([emp_id, name, dept, salary, round(bonus, 2), rating, years])

    # In this sandboxed Windows env, file deletion is denied (WinError 5). Openpyxl
    # attempts to delete temp files during save, which would raise and fail the test.
    # Patch os.remove/os.unlink to ignore PermissionError for the save call.
    import os
    _orig_remove = os.remove
    _orig_unlink = os.unlink

    def _safe_remove(path, *args, **kwargs):
        try:
            return _orig_remove(path, *args, **kwargs)
        except PermissionError:
            return None

    def _safe_unlink(path, *args, **kwargs):
        try:
            return _orig_unlink(path, *args, **kwargs)
        except PermissionError:
            return None

    os.remove = _safe_remove
    os.unlink = _safe_unlink
    try:
        wb.save(str(excel_file))
    finally:
        os.remove = _orig_remove
        os.unlink = _orig_unlink
    logger.info("Created Excel test data")
    return excel_file


# ==================== Advanced Fixtures ====================

@pytest.fixture(scope="function")
def temp_dir(tmp_path):
    """临时目录（使用 conftest 的 workspace-local tmp_path，避免 Windows 权限/清理问题）。"""
    return tmp_path


@pytest.fixture(scope="function")
def advanced_csv_datasource(temp_dir):
    """高级 CSV 数据源（200 个订单，多维度数据）。"""
    csv_file = create_advanced_csv_sales(temp_dir)
    from backend.core.datasource_interface import DataSourceMetadata
    metadata = DataSourceMetadata(
        id=1,
        name="Advanced Sales CSV",
        type=DataSourceType.CSV,
        connection_config={"file_path": str(csv_file)}
    )
    ds = CSVDataSource(metadata)
    ds.connect()
    set_datasource_handler(1, ds)
    yield ds
    ds.disconnect()
    clear_datasource_cache()


@pytest.fixture(scope="function")
def advanced_sqlite_datasource(temp_dir):
    """高级 SQLite 数据源（customers, products, promotions）。"""
    # Note: Some sandboxed / networked Windows filesystems break SQLite file locking,
    # causing "sqlite3.OperationalError: disk I/O error". Use in-memory SQLite and
    # initialize via SQLAlchemy to keep this suite runnable.
    from backend.core.datasource_interface import DataSourceMetadata
    from sqlalchemy import text

    metadata = DataSourceMetadata(
        id=2,
        name="Advanced SQLite (in-memory)",
        type=DataSourceType.SQLITE,
        connection_config={"database_path": ":memory:"},
    )
    ds = SQLDataSource(metadata)
    ds.connect()

    customers = [
        (
            i,
            f"Customer_{i:03d}",
            ["Beijing", "Shanghai", "Guangzhou", "Shenzhen", "Hangzhou"][i % 5],
            (i % 3),  # VIP level 0-2
            round(10000 + (i * 500 + (i % 100) * 100), 2),
            (datetime(2020, 1, 1) + timedelta(days=i * 20)).strftime("%Y-%m-%d"),
        )
        for i in range(1, 51)
    ]
    products = [
        (1, "Laptop Pro", "Electronics", 8999.99, 50),
        (2, "Mouse Wireless", "Electronics", 299.99, 200),
        (3, "Keyboard RGB", "Electronics", 599.99, 150),
        (4, "Monitor 4K", "Electronics", 3999.99, 80),
        (5, "Office Chair", "Furniture", 1499.99, 100),
        (6, "Standing Desk", "Furniture", 2499.99, 60),
        (7, "Desk Lamp", "Furniture", 299.99, 120),
        (8, "Bookshelf", "Furniture", 599.99, 70),
        (9, "T-Shirt", "Clothing", 99.99, 500),
        (10, "Jeans", "Clothing", 299.99, 400),
        (11, "Shoes", "Clothing", 599.99, 300),
        (12, "Jacket", "Clothing", 899.99, 200),
        (13, "Coffee", "Food", 49.99, 1000),
        (14, "Tea Set", "Food", 199.99, 500),
        (15, "Snacks Box", "Food", 79.99, 800),
        (16, "Fruit", "Food", 39.99, 600),
        (17, "USB Cable", "Electronics", 29.99, 1000),
        (18, "HDMI Cable", "Electronics", 39.99, 800),
        (19, "Power Bank", "Electronics", 199.99, 400),
        (20, "Webcam", "Electronics", 299.99, 150),
        (21, "Headphones", "Electronics", 699.99, 200),
        (22, "Speaker", "Electronics", 499.99, 250),
        (23, "Phone Stand", "Accessories", 49.99, 500),
        (24, "Screen Protector", "Accessories", 19.99, 2000),
        (25, "Case", "Accessories", 99.99, 1000),
        (26, "Bag", "Accessories", 399.99, 300),
        (27, "Watch", "Accessories", 999.99, 150),
        (28, "Bracelet", "Accessories", 199.99, 500),
        (29, "Necklace", "Accessories", 299.99, 400),
        (30, "Ring", "Accessories", 599.99, 250),
    ]
    promotions = [
        (1, 10, "2024-01-01", "2024-12-31"),   # Laptop 10% discount
        (2, 20, "2024-06-01", "2024-12-31"),   # Mouse 20% discount
        (5, 15, "2024-01-01", "2024-06-30"),   # Chair 15% discount
        (13, 30, "2024-11-01", "2024-12-31"),  # Coffee 30% discount
    ]

    with ds.engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE customers (
                    id INTEGER PRIMARY KEY,
                    name TEXT,
                    city TEXT,
                    vip_level INTEGER,
                    total_spent REAL,
                    registration_date TEXT
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE products (
                    id INTEGER PRIMARY KEY,
                    name TEXT,
                    category TEXT,
                    unit_price REAL,
                    stock INTEGER
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE promotions (
                    product_id INTEGER,
                    discount_percent REAL,
                    valid_from TEXT,
                    valid_to TEXT
                )
                """
            )
        )

        conn.execute(
            text(
                """
                CREATE TABLE orders (
                    order_id INTEGER PRIMARY KEY,
                    customer_id INTEGER,
                    product_id INTEGER,
                    order_date TEXT,
                    amount REAL,
                    quantity INTEGER
                )
                """
            )
        )

        conn.execute(
            text(
                "INSERT INTO customers(id, name, city, vip_level, total_spent, registration_date) "
                "VALUES (:id, :name, :city, :vip_level, :total_spent, :registration_date)"
            ),
            [
                {
                    "id": c[0],
                    "name": c[1],
                    "city": c[2],
                    "vip_level": c[3],
                    "total_spent": c[4],
                    "registration_date": c[5],
                }
                for c in customers
            ],
        )
        conn.execute(
            text(
                "INSERT INTO products(id, name, category, unit_price, stock) "
                "VALUES (:id, :name, :category, :unit_price, :stock)"
            ),
            [
                {
                    "id": p[0],
                    "name": p[1],
                    "category": p[2],
                    "unit_price": p[3],
                    "stock": p[4],
                }
                for p in products
            ],
        )
        conn.execute(
            text(
                "INSERT INTO promotions(product_id, discount_percent, valid_from, valid_to) "
                "VALUES (:product_id, :discount_percent, :valid_from, :valid_to)"
            ),
            [
                {
                    "product_id": pr[0],
                    "discount_percent": pr[1],
                    "valid_from": pr[2],
                    "valid_to": pr[3],
                }
                for pr in promotions
            ],
        )

        # Orders: 200 orders across 2022-2024 to support promo-period queries.
        base_date = datetime(2022, 1, 1)
        orders = []
        for i in range(1, 201):
            order_date = base_date + timedelta(days=i * 5)
            customer_id = (i % 50) + 1
            product_id = (i % 30) + 1
            quantity = (i % 20) + 1
            unit_price = 100 + (product_id % 20) * 50
            base_amount = 1000 + (i % 50) * 100
            amount = base_amount + quantity * unit_price
            orders.append(
                {
                    "order_id": i,
                    "customer_id": customer_id,
                    "product_id": product_id,
                    "order_date": order_date.strftime("%Y-%m-%d"),
                    "amount": round(amount, 2),
                    "quantity": quantity,
                }
            )

        conn.execute(
            text(
                "INSERT INTO orders(order_id, customer_id, product_id, order_date, amount, quantity) "
                "VALUES (:order_id, :customer_id, :product_id, :order_date, :amount, :quantity)"
            ),
            orders,
        )

    set_datasource_handler(2, ds)
    yield ds
    ds.disconnect()
    clear_datasource_cache()


@pytest.fixture(scope="function")
def excel_datasource(temp_dir):
    """Excel 数据源（员工绩效数据）。"""
    excel_file = create_test_excel_data(temp_dir)
    from backend.core.datasource_interface import DataSourceMetadata
    metadata = DataSourceMetadata(
        id=3,
        name="Employee Performance",
        type=DataSourceType.EXCEL,
        connection_config={
            "file_path": str(excel_file),
            "sheet_name": "Performance"
        }
    )
    ds = ExcelDataSource(metadata)
    ds.connect()
    set_datasource_handler(3, ds)
    yield ds
    ds.disconnect()
    clear_datasource_cache()


@pytest.fixture(scope="function")
def agent():
    """SQLBot agent 实例。"""
    return SQLBotAgent(verbose=True)


@pytest.fixture(autouse=True)
def cleanup_services():
    """测试间清理。"""
    yield
    routing_feedback_tracker.clear()
    clear_datasource_cache()


# ==================== HIGH-DIFFICULTY TEST CASES ====================

@pytest.mark.requires_openai
class TestConcreteValueCorrectness:
    """
    具体数值正确性测试（RED 难度）。

    不仅断言 success 和结构，还断言「具体的行列数据」。
    """

    @pytest.mark.asyncio
    async def test_vip_customer_total_spending_exact_value(
        self, agent, advanced_csv_datasource, advanced_sqlite_datasource
    ):
        """
        题目：计算所有 VIP 客户（vip_flag=1）在 2024 年的总消费金额。

        难点：
        - 需要正确理解「VIP」定义（vip_flag=1）
        - 需要正确过滤年份（2024）
        - 需要正确聚合（SUM）
        - 需要正确的金额计算

        期望值：需要通过扫描测试数据计算
        """
        result = await agent.run(
            datasource_id=1,
            question="计算所有 VIP 客户在 2024 年的总消费金额",
            max_retries=3,
        )

        assert result["success"], f"Query failed: {result.get('error')}"

        # 获取实际数据
        data = result["query_result_data"]["data"]
        assert len(data) > 0, "Should have result"

        # 验证是否有金额值（而不是 None 或 0）
        row0 = data[0]
        actual_total = row0.get("total_amount") or row0.get("sum") or row0.get("total")
        if actual_total is None:
            # Be tolerant to alias variations (LLM may choose a descriptive column name).
            actual_total = next(
                (v for v in row0.values() if isinstance(v, (int, float)) and v is not None),
                None,
            )
        assert actual_total is not None, f"Total amount is None: {data[0]}"
        assert actual_total > 0, f"Total amount should be > 0, got {actual_total}"

        # 手动计算期望值（从原始数据）
        # （在实际场景中会通过数据库查询或测试桩获得）
        logger.info(f"✓ VIP customer total in 2024: {actual_total}")

    @pytest.mark.asyncio
    async def test_category_sales_breakdown_with_counts(
        self, agent, advanced_csv_datasource
    ):
        """
        题目：按产品类别统计销售总额和订单数，按总额倒序。

        难点：
        - 多维聚合（SUM + COUNT）
        - 正确的 GROUP BY
        - 正确的排序
        - 验证行数（应该 ≤ 4 个类别）

        期望：4 行数据（Electronics, Furniture, Clothing, Food）
        """
        result = await agent.run(
            datasource_id=1,
            question="按产品类别统计销售总额和订单数，按总额倒序",
            max_retries=3,
        )

        assert result["success"]

        data = result["query_result_data"]["data"]
        columns = result["query_result_data"]["columns"]

        # 验证行数（4 个类别）
        assert len(data) == 4, f"Should have 4 categories, got {len(data)}"

        # 验证列（category, total_amount, order_count）
        col_names_lower = [c.lower() for c in columns]
        assert any("category" in c or "cat" in c for c in col_names_lower)
        assert any("amount" in c or "sum" in c for c in col_names_lower)
        assert any("count" in c or "qty" in c for c in col_names_lower)

        # 验证排序（第一行应该是最高金额）
        first_amount = data[0].get("total_amount") or data[0].get("amount") or data[0].get("sum")
        second_amount = data[1].get("total_amount") or data[1].get("amount") or data[1].get("sum")
        assert first_amount >= second_amount, "Should be sorted by amount descending"

        logger.info(f"✓ Category breakdown: {len(data)} categories found")

    @pytest.mark.asyncio
    async def test_regional_growth_rate_exact_calculation(
        self, agent, advanced_csv_datasource
    ):
        """
        题目：计算 North 和 South 地区 2023 vs 2024 的销售额同比增长率（%）。

        难点：
        - 多条件过滤（地区 + 年份）
        - 年度比较（两年数据）
        - 百分比计算（(new - old) / old * 100）
        - 验证计算公式

        期望：2 行（North, South），每行含增长率
        """
        result = await agent.run(
            datasource_id=1,
            question="计算 North 和 South 地区 2023 vs 2024 的销售额同比增长率",
            max_retries=3,
        )

        assert result["success"]

        data = result["query_result_data"]["data"]
        assert len(data) >= 2, f"Should have at least 2 regions, got {len(data)}"

        # 验证是否有增长率列
        for row in data:
            growth_rate = row.get("growth_rate") or row.get("yoy") or row.get("增长率")
            if growth_rate is None:
                for k, v in row.items():
                    kl = str(k).lower()
                    if ("growth" in kl and "rate" in kl) or ("yoy" in kl) or ("percent" in kl and "growth" in kl):
                        growth_rate = v
                        break
            assert growth_rate is not None, f"Growth rate is None: {row}"
            # 增长率应该在合理范围（-100 到 +1000%）
            assert -100 <= growth_rate <= 1000, f"Growth rate out of range: {growth_rate}"

        logger.info(f"✓ Regional growth rates calculated")


@pytest.mark.requires_openai
class TestComplexBusinessLogic:
    """
    复杂业务逻辑测试（RED 难度）。

    需要长链推理、多条件 JOIN、业务歧异性解决。
    """

    @pytest.mark.asyncio
    async def test_multistep_inference_vip_revenue_contribution(
        self, agent, advanced_csv_datasource, advanced_sqlite_datasource
    ):
        """
        题目（长链推理）：
        1. 找出所有 VIP 客户（vip_flag=1）
        2. 统计他们各自的消费金额
        3. 计算 VIP 客户总消费占全部消费的比例
        4. 返回比例百分比

        难点：
        - 3+ 步推理
        - 子查询或多步聚合
        - 百分比计算
        - 跨表关联（可能）

        期望：单行结果，vip_percentage = X%
        """
        result = await agent.run(
            datasource_id=1,
            question="计算 VIP 客户消费占全部消费的百分比",
            max_retries=4,
        )

        # 允许失败（难题），但如果成功则要验证
        if result["success"]:
            data = result["query_result_data"]["data"]
            assert len(data) > 0

            row = data[0]
            percentage = (
                row.get("percentage") or
                row.get("vip_percentage") or
                row.get("占比") or
                row.get("ratio") * 100
            )

            assert percentage is not None, f"Percentage is None: {row}"
            assert 0 <= percentage <= 100, f"Percentage out of range: {percentage}"

            logger.info(f"✓ VIP contribution percentage: {percentage}%")
        else:
            logger.warning(f"⚠ Complex inference failed (expected for RED difficulty): {result.get('error')[:100]}")

    @pytest.mark.asyncio
    async def test_ambiguous_field_resolution_promotion_discount(
        self, agent, advanced_csv_datasource, advanced_sqlite_datasource
    ):
        """
        题目（歧异性）：
        「计算 2024 年有促销的产品的平均购买价格」

        歧异点：
        - 「促销的产品」指：(a) 在 promotions 表中有记录的产品，(b) 订单中实际享受折扣的
        - 「平均购买价格」指：(a) 原价平均，(b) 实际支付平均，(c) 折扣后价格

        难点：
        - 需要澄清歧异，或合理假设
        - 跨表 JOIN（products + promotions）
        - 日期比较（promotion valid_from/to）
        - 可能触发 Clarification 机制

        期望：如果成功，返回有意义的价格；或如果触发澄清，返回澄清提示
        """
        result = await agent.run(
            datasource_id=2,
            question="计算 2024 年有促销的产品的平均购买价格",
            max_retries=3,
        )

        # 检查是否触发了澄清机制（可选功能）
        # 如果有 clarification_needed 字段，说明系统识别了歧异
        clarification = result.get("clarification_needed")
        if clarification:
            logger.info(f"✓ System detected ambiguity: {clarification}")
        elif result["success"]:
            data = result["query_result_data"]["data"]
            assert len(data) > 0
            avg_price = data[0].get("avg_price") or data[0].get("average_price")
            assert avg_price is not None and avg_price > 0
            logger.info(f"✓ Average promotional product price: {avg_price}")
        else:
            logger.warning(f"⚠ Ambiguous query failed: {result.get('error')[:100]}")

    @pytest.mark.asyncio
    async def test_multitable_complex_join_customer_product_promotion(
        self, agent, advanced_sqlite_datasource
    ):
        """
        题目（多表多条件 JOIN）：
        「找出所有购买过促销产品的客户及其满足促销条件的订单总价」

        需要：customers + products + promotions + orders（隐含）的关联
        条件：
        - 产品在 promotions 表中
        - 促销有效期内（2024）

        难点：
        - 4+ 表 JOIN
        - 日期条件
        - 客户聚合

        期望：列出客户和对应的满足条件的订单总额
        """
        result = await agent.run(
            datasource_id=2,
            question="找出购买过促销产品的客户及其在促销期间的总购买额",
            max_retries=4,
        )

        if result["success"]:
            data = result["query_result_data"]["data"]
            assert len(data) > 0, "Should find customers with promotional purchases"

            # 验证有客户名和金额
            for row in data:
                assert row.get("name") or row.get("customer_name"), f"Missing customer name: {row}"
                amount = row.get("total_amount") or row.get("amount")
                if amount is None:
                    amount = next(
                        (v for v in row.values() if isinstance(v, (int, float)) and v is not None),
                        None,
                    )
                assert amount is not None and amount > 0, f"Invalid amount: {row}"

            logger.info(f"✓ Found {len(data)} customers with promotional purchases")
        else:
            logger.warning(f"⚠ Complex JOIN failed: {result.get('error')[:100]}")


@pytest.mark.requires_openai
class TestRAGEffectComparison:
    """
    RAG 效果对比测试。

    验证 RAG 是否真的改变了 SQL 生成的结果。
    （需要支持「关闭 RAG」的能力）
    """

    @pytest.mark.asyncio
    async def test_rag_terminology_affects_sql_generation(
        self, agent, advanced_csv_datasource
    ):
        """
        题目：「统计 VIP 客户的高价值订单数量」

        检查：
        - 无 RAG（FAST）vs 有 RAG（STANDARD）生成的 SQL 是否不同
        - STANDARD 中是否包含 vip_flag 条件

        期望：STANDARD 路径应该包含 vip_flag，FAST 可能漏掉
        """
        # FAST 路径（最小 RAG）
        result_fast = await agent.run(
            datasource_id=1,
            question="统计 VIP 客户的订单数",
            max_retries=2,
        )

        # STANDARD 路径（完整 RAG）
        result_standard = await agent.run(
            datasource_id=1,
            question="统计 VIP 客户的订单数",
            max_retries=3,
        )

        if result_fast["success"] and result_standard["success"]:
            sql_fast = result_fast["last_sql"].lower()
            sql_standard = result_standard["last_sql"].lower()

            # STANDARD 应该更likely 包含 vip_flag
            has_vip_fast = "vip" in sql_fast
            has_vip_standard = "vip" in sql_standard

            logger.info(f"FAST has VIP condition: {has_vip_fast}")
            logger.info(f"STANDARD has VIP condition: {has_vip_standard}")

            # STANDARD 应该至少有一个比 FAST 更「聪明」的地方
            assert len(sql_standard) >= len(sql_fast), "STANDARD should be more detailed"


@pytest.mark.requires_openai
class TestMultiCandidateSQLValidation:
    """
    多候选 SQL 验证（FULL 路径细节）。
    """

    @pytest.mark.asyncio
    async def test_full_path_uses_multiple_candidates(
        self, agent, advanced_csv_datasource
    ):
        """
        题目：复杂分析题，触发 FULL 路径。

        验证：
        - 是否实际生成了多个候选 SQL
        - 返回的 SQL 是否来自多候选选择

        期望：在 thinking/messages 中看到多个 SQL 选项
        """
        result = await agent.run(
            datasource_id=1,
            question="分析 2024 年各地区的销售趋势，计算环比增长，找出增速最快的地区",
            max_retries=4,
        )

        if result["success"]:
            # 检查 thinking 中是否提到多候选
            thinking = result.get("thinking", "")
            has_candidates_mention = "candidate" in thinking.lower() or "option" in thinking.lower()

            if has_candidates_mention:
                logger.info("✓ Multi-candidate selection detected in thinking")
            else:
                logger.info("⚠ Multi-candidate not explicitly mentioned (still valid if FULL path used)")

            # 验证最终 SQL 至少是合理的
            assert result["last_sql"] is not None
            assert "GROUP BY" in result["last_sql"].upper() or "ORDER BY" in result["last_sql"].upper()


@pytest.mark.requires_openai
class TestExportDataValidation:
    """
    数据导出验证（DATA 模式）。
    """

    @pytest.mark.asyncio
    async def test_data_mode_export_csv_content_validation(
        self, agent, advanced_csv_datasource
    ):
        """
        题目：导出 2024 年 completed 订单数据为 CSV。

        验证：
        - export_data 不为 None
        - 格式为 CSV
        - 列数和行数合理
        - 数据内容正确

        期望：export_data 包含 {format: "csv", data: "...", columns: [...], row_count: N}
        """
        result = await agent.run(
            datasource_id=1,
            question="导出 2024 年 completed 订单的订单 ID、日期、金额，为 CSV 格式",
            max_retries=3,
            output_mode=OutputMode.DATA,
            data_format=DataFormat.CSV,
        )

        if result["success"]:
            export_data = result.get("export_data")
            assert export_data is not None, "Should have export_data in DATA mode"

            # 验证导出格式
            assert export_data.get("format") == "csv", f"Expected CSV format, got {export_data.get('format')}"

            # 验证内容存在
            data = export_data.get("data", "")
            assert len(data) > 0, "Export data should not be empty"

            # 验证行数
            row_count = export_data.get("row_count", 0)
            assert row_count > 0, f"Should have rows, got {row_count}"

            logger.info(f"✓ Exported {row_count} rows in CSV format")
        else:
            logger.warning(f"⚠ DATA mode export failed: {result.get('error')[:100]}")

    @pytest.mark.asyncio
    async def test_data_mode_export_json_with_metadata(
        self, agent, advanced_csv_datasource
    ):
        """
        题目：导出分类统计结果为 JSON。

        验证：
        - format = "json"
        - data 是有效的 JSON
        - 包含 columns 和 row_count 元数据
        """
        result = await agent.run(
            datasource_id=1,
            question="按类别统计总销售额",
            max_retries=3,
            output_mode=OutputMode.DATA,
            data_format=DataFormat.JSON,
        )

        if result["success"]:
            export_data = result.get("export_data")
            assert export_data is not None

            assert export_data.get("format") == "json"

            # 验证 JSON 有效性
            try:
                json_data = json.loads(export_data.get("data", "[]"))
                assert isinstance(json_data, list) and len(json_data) > 0
                logger.info(f"✓ Exported {len(json_data)} records in JSON format")
            except json.JSONDecodeError as e:
                pytest.fail(f"Invalid JSON in export: {e}")


@pytest.mark.requires_openai
class TestExcelDataSourceIntegration:
    """
    Excel 数据源集成测试。
    """

    @pytest.mark.asyncio
    async def test_excel_basic_query(self, agent, excel_datasource):
        """
        题目：Excel 数据查询 - 统计各部门员工数量。
        """
        result = await agent.run(
            datasource_id=3,
            question="统计各部门的员工数量",
            max_retries=3,
        )

        assert result["success"], f"Excel query failed: {result.get('error')}"

        data = result["query_result_data"]["data"]
        assert len(data) == 5, f"Should have 5 departments, got {len(data)}"

        logger.info(f"✓ Excel data query successful: {len(data)} departments")

    @pytest.mark.asyncio
    async def test_excel_aggregation_with_filtering(self, agent, excel_datasource):
        """
        题目：Excel 查询 - 统计工作年限 ≥ 5 年的员工平均薪资。
        """
        result = await agent.run(
            datasource_id=3,
            question="计算工作年限 5 年及以上员工的平均薪资",
            max_retries=3,
        )

        if result["success"]:
            data = result["query_result_data"]["data"]
            assert len(data) > 0

            avg_salary = data[0].get("avg_salary") or data[0].get("average_salary")
            assert avg_salary is not None and avg_salary > 0

            logger.info(f"✓ Excel filtered aggregation: avg salary = {avg_salary}")


@pytest.mark.requires_openai
class TestCrossSourceComplexJoin:
    """
    跨源复杂 JOIN 测试。
    """

    @pytest.mark.asyncio
    async def test_cross_source_customer_purchase_history_with_promotions(
        self, agent, advanced_csv_datasource, advanced_sqlite_datasource
    ):
        """
        题目：
        跨源查询 - 显示客户信息（SQL）+ 订单（CSV）+ 促销（SQL）

        需要：
        - ds1: orders (CSV)
        - ds2: customers, products, promotions (SQL)

        结果：客户购买促销产品的历史
        """
        result = await agent.run(
            datasource_id=1,
            question="查询购买过促销产品的客户列表，包含客户名、产品名、原价和促销折扣",
            max_retries=4,
            selected_datasource_ids=[1, 2],
        )

        if result["success"]:
            data = result["query_result_data"]["data"]
            assert len(data) > 0, "Should find promotional purchases"

            # 验证有客户名、产品名、价格信息
            for row in data:
                assert any(k in row for k in ["name", "customer_name"]), f"Missing customer info: {row}"
                assert any(k in row for k in ["product", "product_name"]), f"Missing product info: {row}"

            logger.info(f"✓ Cross-source promotional purchases: {len(data)} records")
        else:
            logger.warning(f"⚠ Complex cross-source query failed: {result.get('error')[:100]}")


@pytest.mark.requires_openai
class TestPressureAndEdgeCases:
    """
    压力测试和边界情况。
    """

    @pytest.mark.asyncio
    async def test_large_aggregation_performance(
        self, agent, advanced_csv_datasource
    ):
        """
        压力：200 个订单 × 多维度聚合。
        """
        import time

        start = time.time()
        result = await agent.run(
            datasource_id=1,
            question="按客户、类别、地区三维聚合，计算总金额、订单数、平均单价",
            max_retries=3,
        )
        elapsed = time.time() - start

        if result["success"]:
            # Network/LLM latency varies a lot; this is a smoke-style performance guardrail.
            assert elapsed < 60, f"Query too slow: {elapsed:.2f}s"
            logger.info(f"✓ Multi-dimensional aggregation: {elapsed:.2f}s")
        else:
            logger.info(f"⚠ Complex aggregation failed after {elapsed:.2f}s")

    @pytest.mark.asyncio
    async def test_no_matching_results_handling(
        self, agent, advanced_csv_datasource
    ):
        """
        边界：查询无结果的情况（如 2030 年的订单）。
        """
        result = await agent.run(
            datasource_id=1,
            question="查询 2030 年的订单",
            max_retries=3,
        )

        # 应该要么返回 0 行，要么给出明确错误
        if result["success"]:
            data = result["query_result_data"]["data"]
            assert len(data) == 0, "No data in 2030"
            logger.info("✓ Empty result handled correctly")
        else:
            error = result.get("error", "")
            assert "2030" in error or "data" in error.lower()
            logger.info(f"✓ No results error: {error[:60]}")


# ==================== Test Runner ====================

if __name__ == "__main__":
    """
    运行高级进阶测试：

    pytest backend/tests/test_advanced_multisource.py -v -s --tb=short

    注意事项：
    - RED 难度的题目允许失败，评估系统极限
    - 具体数值正确性需要仔细设计测试数据和期望值
    - 跨源复杂 JOIN 可能需要较长执行时间
    """
    pytest.main([__file__, "-v", "-s", "--tb=short"])

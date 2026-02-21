"""
Smoke tests: CSV + in-memory SQLite, varied end-to-end cases.
- Single-source: 简单列表、过滤、聚合、Top-N、按时间聚合
- Cross-source: JOIN 明细、按城市聚合
- 断言：除流程外，校验结果数值与预计算期望一致（结果正确性）。
"""
import pytest

pytest.importorskip("duckdb")
pytestmark = pytest.mark.requires_openai
import csv
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

from backend.agents.sqlbot_agent import SQLBotAgent
from backend.agents.tools.datasource_manager import set_datasource_handler, clear_datasource_cache
from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
from backend.adapters.csv_datasource import CSVDataSource
from backend.adapters.sql_datasource import SQLDataSource


# ---------- 与 fixture 一致的数据生成（用于预计算期望） ----------

def _build_orders():
    """与 create_small_csv 完全一致的 80 条订单，用于计算期望值。"""
    base_date = datetime(2023, 1, 1)
    statuses = ["pending", "completed", "shipped", "cancelled"]
    regions = ["North", "South", "East", "West"]
    orders = []
    for i in range(1, 81):
        orders.append({
            "order_id": i,
            "customer_id": (i % 20) + 1,
            "amount": round(50 + (i % 30) * 10 + (i % 7) * 5, 2),
            "quantity": (i % 5) + 1,
            "order_date": (base_date + timedelta(days=i * 5)).strftime("%Y-%m-%d"),
            "status": statuses[i % 4],
            "region": regions[i % 4],
        })
    return orders


def _build_customer_city():
    """customer_id -> city，与 sqlite_memory_datasource 一致。"""
    cities = ["Beijing", "Shanghai", "Guangzhou", "Shenzhen", "Hangzhou", "Chengdu", "Nanjing", "Wuhan", "Xian", "Tianjin",
              "Suzhou", "Ningbo", "Dongguan", "Qingdao", "Changsha", "Zhengzhou", "Shenyang", "Dalian", "Xiamen", "Kunming"]
    return {i: cities[(i - 1) % len(cities)] for i in range(1, 21)}


def create_small_csv(tmp_path: Path) -> Path:
    """Orders CSV: ~80 rows，与 _build_orders() 一致."""
    csv_file = tmp_path / "orders.csv"
    orders = _build_orders()
    with open(csv_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=orders[0].keys())
        writer.writeheader()
        writer.writerows(orders)
    return csv_file


def _rows_as_dicts(qrd):
    """将 query_result_data 的 data + columns 转为 list[dict]，便于按列名取值。"""
    if not qrd or not qrd.get("data"):
        return []
    cols = qrd.get("columns") or []
    rows = qrd["data"]
    out = []
    for row in rows:
        if isinstance(row, dict):
            out.append(row)
        else:
            out.append(dict(zip(cols, row)))
    return out


def _get_numeric_value(row, *candidate_keys):
    """从一行中取第一个存在的数值（用于 count/sum 等单值）。"""
    for key in candidate_keys:
        if key in row:
            try:
                return float(row[key])
            except (TypeError, ValueError):
                pass
    # 若未匹配到已知列名，取第一个可转为数字的值
    for k, v in row.items():
        try:
            return float(v)
        except (TypeError, ValueError):
            pass
    return None


# ==================== Fixtures ====================


@pytest.fixture(scope="function")
def temp_dir(tmp_path):
    yield tmp_path


@pytest.fixture(scope="function")
def small_csv_datasource(temp_dir):
    """Small CSV orders, registered as datasource id=1."""
    csv_file = create_small_csv(temp_dir)
    metadata = DataSourceMetadata(
        id=1,
        name="Orders CSV",
        type=DataSourceType.CSV,
        connection_config={"file_path": str(csv_file)},
    )
    ds = CSVDataSource(metadata)
    ds.connect()
    set_datasource_handler(1, ds)
    yield ds
    ds.disconnect()
    clear_datasource_cache()


@pytest.fixture(scope="function")
def sqlite_memory_datasource(temp_dir):
    """In-memory SQLite: 20 customers (id/name/city), aligned with CSV customer_id 1-20."""
    from sqlalchemy import create_engine, text, inspect, MetaData
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    cities = ["Beijing", "Shanghai", "Guangzhou", "Shenzhen", "Hangzhou", "Chengdu", "Nanjing", "Wuhan", "Xian", "Tianjin",
              "Suzhou", "Ningbo", "Dongguan", "Qingdao", "Changsha", "Zhengzhou", "Shenyang", "Dalian", "Xiamen", "Kunming"]
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE customers (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                city TEXT
            )
        """))
        for i in range(1, 21):
            conn.execute(
                text("INSERT INTO customers(id, name, city) VALUES (:id, :name, :city)"),
                {"id": i, "name": f"Customer_{i}", "city": cities[(i - 1) % len(cities)]},
            )

    metadata = DataSourceMetadata(
        id=2,
        name="Test SQLite",
        type=DataSourceType.SQLITE,
        connection_config={"database_path": ":memory:"},
    )
    ds = SQLDataSource(metadata)
    ds.engine = engine
    ds._inspector = inspect(engine)
    ds._metadata_obj = MetaData()
    ds._connected = True
    set_datasource_handler(2, ds)
    yield ds
    ds.disconnect()
    clear_datasource_cache()


@pytest.fixture(scope="function")
def agent():
    return SQLBotAgent(verbose=True)


@pytest.fixture(autouse=True)
def cleanup_services():
    yield
    from backend.modules.rag.schema_relationships import schema_relationship_service
    from backend.modules.routing_feedback import routing_feedback_tracker
    from backend.agents.tools.cross_source_tools import close_unified_engine

    schema_relationship_service.clear()
    routing_feedback_tracker.clear()
    clear_datasource_cache()
    close_unified_engine()


# ==================== Smoke tests ====================


@pytest.mark.requires_openai
@pytest.mark.asyncio
async def test_single_source_simple(agent, small_csv_datasource):
    """单源：简单列表 + 排序；校验前10条订单的 order_id 集合正确."""
    orders = _build_orders()
    expected_first_10 = sorted(orders, key=lambda x: x["order_date"])[:10]
    expected_order_ids = {o["order_id"] for o in expected_first_10}

    result = await agent.run(
        datasource_id=1,
        question="列出前10条订单，按订单日期排序",
        max_retries=2,
    )
    assert result["success"], result.get("error")
    qrd = result.get("query_result_data")
    assert qrd is not None
    rows = _rows_as_dicts(qrd)
    assert len(rows) == 10, f"expected 10 rows, got {len(rows)}"
    # 列名可能是 order_id / order_id 等，不区分大小写找
    def find_order_id(r):
        for k, v in r.items():
            if "order" in k.lower() and "id" in k.lower():
                try:
                    return int(float(v))
                except (TypeError, ValueError):
                    pass
        return None
    returned_ids = {find_order_id(r) for r in rows if find_order_id(r) is not None}
    assert returned_ids == expected_order_ids, f"order_id set mismatch: got {returned_ids}, expected {expected_order_ids}"


@pytest.mark.requires_openai
@pytest.mark.asyncio
async def test_single_source_filter(agent, small_csv_datasource):
    """单源：条件过滤；校验 2024 年订单条数 = 8."""
    orders = _build_orders()
    expected_2024_count = sum(1 for o in orders if o["order_date"].startswith("2024"))

    result = await agent.run(
        datasource_id=1,
        question="2024年的订单有多少条？",
        max_retries=2,
    )
    assert result["success"], result.get("error")
    qrd = result.get("query_result_data")
    assert qrd is not None
    rows = _rows_as_dicts(qrd)
    assert len(rows) >= 1
    # 可能返回一行一列（count）或一列多行（list），取 count 值
    first = rows[0]
    count_val = _get_numeric_value(first, "count", "cnt", "订单数", "count(*)", "total")
    if count_val is None:
        count_val = len(rows)
    assert int(count_val) == expected_2024_count, f"expected 2024 count={expected_2024_count}, got {count_val}"


@pytest.mark.requires_openai
@pytest.mark.asyncio
async def test_single_source_aggregation(agent, small_csv_datasource):
    """单源：按状态聚合；校验 4 个状态且总金额与全表总和一致."""
    orders = _build_orders()
    expected_total_amount = sum(o["amount"] for o in orders)
    by_status = defaultdict(lambda: {"count": 0, "amount": 0.0})
    for o in orders:
        by_status[o["status"]]["count"] += 1
        by_status[o["status"]]["amount"] += o["amount"]
    assert len(by_status) == 4

    result = await agent.run(
        datasource_id=1,
        question="按订单状态统计订单数量和总金额",
        max_retries=2,
    )
    assert result["success"], result.get("error")
    qrd = result.get("query_result_data")
    assert qrd is not None
    rows = _rows_as_dicts(qrd)
    assert len(rows) == 4, f"expected 4 status groups, got {len(rows)}"
    # 解析金额列（可能叫 sum(amount)、total_amount、amount 等）
    total_returned = 0.0
    for r in rows:
        for k, v in r.items():
            if v is None:
                continue
            if "amount" in k.lower() or "sum" in k.lower() or "total" in k.lower():
                try:
                    total_returned += float(v)
                    break
                except (TypeError, ValueError):
                    pass
    assert abs(total_returned - expected_total_amount) < 0.01, (
        f"total amount mismatch: got {total_returned}, expected {expected_total_amount}"
    )


@pytest.mark.requires_openai
@pytest.mark.asyncio
async def test_single_source_top_n(agent, small_csv_datasource):
    """单源：Top-5 金额；校验返回的 5 个金额与真实前 5 名一致."""
    orders = _build_orders()
    expected_top5_amounts = sorted([o["amount"] for o in orders], reverse=True)[:5]

    result = await agent.run(
        datasource_id=1,
        question="销售额最高的5笔订单是哪些？显示订单号、金额和日期",
        max_retries=2,
    )
    assert result["success"], result.get("error")
    qrd = result.get("query_result_data")
    assert qrd is not None
    rows = _rows_as_dicts(qrd)
    assert len(rows) == 5, f"expected 5 rows, got {len(rows)}"
    returned_amounts = []
    for r in rows:
        for k, v in r.items():
            if v is None:
                continue
            if "amount" in k.lower() or "金额" in k or "amount" in k:
                try:
                    returned_amounts.append(round(float(v), 2))
                    break
                except (TypeError, ValueError):
                    pass
    assert set(returned_amounts) == set(expected_top5_amounts), (
        f"top5 amounts mismatch: got {sorted(returned_amounts, reverse=True)}, expected {expected_top5_amounts}"
    )


def _normalize_month_to_2024(v):
    """将各种月份表示转为 2024-01 / 2024-02。"""
    if v is None:
        return None
    vs = str(v).strip()
    if "2024" in vs and "-" in vs and len(vs) >= 7:
        return vs[:7]
    try:
        n = int(float(vs))
        if 1 <= n <= 12:
            return f"2024-{n:02d}"
    except (TypeError, ValueError):
        pass
    low = vs.lower()
    if low in ("1", "jan", "january", "01"):
        return "2024-01"
    if low in ("2", "feb", "february", "02"):
        return "2024-02"
    return None


@pytest.mark.requires_openai
@pytest.mark.asyncio
async def test_single_source_date_agg(agent, small_csv_datasource):
    """单源：2024 年各月金额；校验总金额正确，且各月金额与预计算一致（支持多种月份格式）."""
    orders = _build_orders()
    monthly = defaultdict(float)
    for o in orders:
        if o["order_date"].startswith("2024"):
            month = o["order_date"][:7]
            monthly[month] += o["amount"]
    expected_months = sorted(monthly.keys())
    expected_totals = {m: round(monthly[m], 2) for m in expected_months}
    expected_2024_total = round(sum(monthly[m] for m in expected_months), 2)

    result = await agent.run(
        datasource_id=1,
        question="2024年各月的订单总金额分别是多少？",
        max_retries=2,
    )
    assert result["success"], result.get("error")
    qrd = result.get("query_result_data")
    assert qrd is not None
    rows = _rows_as_dicts(qrd)
    assert len(rows) >= 1
    returned_by_month = {}
    for r in rows:
        month_val = None
        amount_val = None
        for k, v in r.items():
            if v is None:
                continue
            vs = str(v).strip()
            if "2024" in vs and "-" in vs and len(vs) >= 7:
                month_val = vs[:7]
            elif "month" in k.lower() or "月" in k or "月份" in k:
                month_val = _normalize_month_to_2024(v)
            if k and ("amount" in k.lower() or "sum" in k.lower() or "total" in k.lower() or "金额" in k):
                try:
                    amount_val = round(float(v), 2)
                    break
                except (TypeError, ValueError):
                    pass
        if month_val is None:
            month_val = _normalize_month_to_2024(next((v for k, v in r.items() if v is not None), None))
        if amount_val is None:
            for k, v in r.items():
                try:
                    amount_val = round(float(v), 2)
                    if month_val and amount_val > 0:
                        break
                except (TypeError, ValueError):
                    pass
        if month_val and amount_val is not None:
            returned_by_month[month_val] = amount_val
    total_returned = sum(returned_by_month.values())
    assert abs(total_returned - expected_2024_total) < 0.02, (
        f"2024 total amount: got {total_returned}, expected {expected_2024_total}"
    )
    for m in expected_months:
        assert m in returned_by_month, f"missing month {m} in result (got {list(returned_by_month.keys())})"
        assert abs(returned_by_month[m] - expected_totals[m]) < 0.02, (
            f"month {m} amount: got {returned_by_month[m]}, expected {expected_totals[m]}"
        )


@pytest.mark.requires_openai
@pytest.mark.asyncio
async def test_cross_source_join(agent, small_csv_datasource, sqlite_memory_datasource):
    """跨源：订单+客户明细；校验行数、JOIN 存在，且至少一行城市在期望客户城市集合中."""
    customer_city = _build_customer_city()
    expected_cities = set(customer_city.values())

    result = await agent.run(
        datasource_id=1,
        question="查询订单对应的客户姓名和城市，只要前10条",
        max_retries=3,
        selected_datasource_ids=[1, 2],
    )
    assert result["success"], result.get("error")
    qrd = result.get("query_result_data")
    assert qrd is not None
    rows = _rows_as_dicts(qrd)
    assert len(rows) >= 1 and len(rows) <= 10
    last_sql = result.get("last_sql") or ""
    assert "JOIN" in last_sql.upper() or "ds2_" in last_sql, "should use JOIN or unified table"
    # 结果正确性：至少有一行的城市属于我们的 20 个客户城市
    cities_in_result = set()
    for r in rows:
        for k, v in r.items():
            if v and ("city" in k.lower() or "城市" in k):
                cities_in_result.add(str(v).strip())
                break
    assert cities_in_result & expected_cities, (
        f"returned cities {cities_in_result} should intersect expected {expected_cities}"
    )


@pytest.mark.requires_openai
@pytest.mark.asyncio
async def test_cross_source_aggregation(agent, small_csv_datasource, sqlite_memory_datasource):
    """跨源：按城市汇总金额；校验前 5 个城市及第一名金额与预计算一致."""
    orders = _build_orders()
    customer_city = _build_customer_city()
    city_amount = defaultdict(float)
    for o in orders:
        cid = o["customer_id"]
        if cid in customer_city:
            city_amount[customer_city[cid]] += o["amount"]
    expected_top5 = sorted(city_amount.items(), key=lambda x: -x[1])[:5]
    expected_first_city = expected_top5[0][0]
    expected_first_amount = round(expected_top5[0][1], 2)

    result = await agent.run(
        datasource_id=1,
        question="每个城市的客户订单总金额是多少？按金额从高到低取前5个城市",
        max_retries=3,
        selected_datasource_ids=[1, 2],
    )
    assert result["success"], result.get("error")
    qrd = result.get("query_result_data")
    assert qrd is not None
    rows = _rows_as_dicts(qrd)
    assert len(rows) >= 1 and len(rows) <= 5
    last_sql = result.get("last_sql") or ""
    assert "JOIN" in last_sql.upper() or "ds2_" in last_sql
    # 第一行应为金额最高的城市
    first_row = rows[0]
    city_val = None
    amount_val = None
    for k, v in first_row.items():
        if v is None:
            continue
        if "city" in k.lower() or "城市" in k:
            city_val = str(v).strip()
        if "amount" in k.lower() or "sum" in k.lower() or "total" in k.lower() or "金额" in k:
            try:
                amount_val = round(float(v), 2)
                break
            except (TypeError, ValueError):
                pass
    assert city_val == expected_first_city, f"top city: got {city_val}, expected {expected_first_city}"
    assert amount_val is not None and abs(amount_val - expected_first_amount) < 0.02, (
        f"top city amount: got {amount_val}, expected {expected_first_amount}"
    )


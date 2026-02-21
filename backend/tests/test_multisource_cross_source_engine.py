import json
from pathlib import Path

import pytest


duckdb = pytest.importorskip("duckdb")


def _write_csv(path: Path, header: str, rows: list[str]) -> None:
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")


@pytest.fixture
def csv_ds(tmp_path):
    from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
    from backend.adapters.csv_datasource import CSVDataSource

    orders_csv = tmp_path / "orders.csv"
    _write_csv(
        orders_csv,
        "order_id,customer_id,amount",
        [
            "1,1,120.0",
            "2,1,80.0",
            "3,2,200.0",
            "4,3,50.0",
        ],
    )

    metadata = DataSourceMetadata(
        id="csv_orders",
        name="CSV Orders",
        type=DataSourceType.CSV,
        connection_config={
            "file_path": str(orders_csv),
            "table_name": "orders",
            "auto_detect": True,
            "has_header": True,
        },
    )
    ds = CSVDataSource(metadata)
    ds.connect()
    yield ds
    ds.disconnect()


@pytest.fixture
def sqlite_ds(tmp_path):
    from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
    from backend.adapters.sql_datasource import SQLDataSource

    metadata = DataSourceMetadata(
        id="sqlite_customers",
        name="SQLite Customers",
        type=DataSourceType.SQLITE,
        connection_config={"database_path": ":memory:"},
    )
    ds = SQLDataSource(metadata)
    ds.connect()
    # Initialize schema/data via the datasource itself to avoid file-based SQLite I/O issues.
    ds.execute_query(
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL
        )
        """
    )
    ds.execute_query(
        """
        INSERT INTO customers(id, customer_name) VALUES
            (1,'Alice'),
            (2,'Bob'),
            (3,'Carol')
        """
    )
    yield ds
    ds.disconnect()


def test_unified_engine_cross_source_join_and_window(csv_ds, sqlite_ds):
    from backend.core.unified_engine import UnifiedQueryEngine

    engine = UnifiedQueryEngine()
    try:
        engine.register_datasource(1, csv_ds)
        engine.register_datasource(2, sqlite_ds)

        sql = """
        WITH order_totals AS (
            SELECT customer_id, SUM(amount) AS total_amount
            FROM ds1_orders
            GROUP BY customer_id
        ),
        ranked AS (
            SELECT customer_id, total_amount,
                   ROW_NUMBER() OVER (ORDER BY total_amount DESC) AS rn
            FROM order_totals
        )
        SELECT r.customer_id, c.customer_name, r.total_amount
        FROM ranked r
        JOIN ds2_customers c ON c.id = r.customer_id
        WHERE r.rn <= 2
        ORDER BY r.total_amount DESC
        LIMIT 10
        """
        result = engine.execute_query(sql, limit=1000)
        assert result.success is True, result.error_message
        assert result.row_count == 2
        assert result.columns == ["customer_id", "customer_name", "total_amount"]
        assert result.data[0]["customer_name"] in {"Alice", "Bob"}
    finally:
        engine.close()


def test_cross_source_tools_schema_and_execute(csv_ds, sqlite_ds):
    from backend.agents.tools.datasource_manager import set_datasource_handler
    from backend.agents.tools.cross_source_tools import get_cross_source_schema, execute_cross_source_sql

    set_datasource_handler(1, csv_ds)
    set_datasource_handler(2, sqlite_ds)

    schema_body = json.loads(get_cross_source_schema.invoke({"datasource_ids": [1, 2]}))
    assert "schema" in schema_body
    assert "table_mapping" in schema_body
    assert "ds1_orders" in schema_body["table_mapping"]
    assert "ds2_customers" in schema_body["table_mapping"]
    assert schema_body["table_mapping"]["ds1_orders"]["datasource_id"] == 1
    assert schema_body["table_mapping"]["ds2_customers"]["datasource_id"] == 2

    query_body = json.loads(
        execute_cross_source_sql.invoke(
            {
                "datasource_ids": [1, 2],
                "sql": """
                SELECT c.customer_name, SUM(o.amount) AS total_amount
                FROM ds1_orders o
                JOIN ds2_customers c ON c.id = o.customer_id
                GROUP BY c.customer_name
                ORDER BY total_amount DESC
                LIMIT 100
                """,
                "limit": 1000,
            }
        )
    )
    assert query_body["success"] is True, query_body.get("error_message")
    assert query_body["row_count"] == 3
    assert set(query_body["columns"]) == {"customer_name", "total_amount"}

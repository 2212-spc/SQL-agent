import json
from pathlib import Path

import pytest


@pytest.fixture
def sqlite_ds():
    from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
    from backend.adapters.sql_datasource import SQLDataSource

    # Use in-memory SQLite via SQLAlchemy StaticPool to avoid filesystem/journal deletes.
    from sqlalchemy import create_engine, text, inspect, MetaData
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS customers"))
        conn.execute(text("DROP TABLE IF EXISTS orders"))
        conn.execute(text("""
            CREATE TABLE customers (
                id INTEGER PRIMARY KEY,
                customer_name TEXT NOT NULL,
                city TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL,
                order_date TEXT NOT NULL,
                amount REAL NOT NULL
            )
        """))
        conn.execute(
            text("INSERT INTO customers(id, customer_name, city) VALUES (1,'Alice','Beijing'),(2,'Bob','Shanghai'),(3,'Carol','Beijing')")
        )
        conn.execute(
            text("INSERT INTO orders(id, customer_id, order_date, amount) VALUES (10,1,'2024-01-01',120.0),(11,1,'2024-01-02',80.0),(12,2,'2024-01-03',200.0),(13,3,'2024-01-04',50.0)")
        )

    metadata = DataSourceMetadata(
        id="sqlite_test",
        name="SQLite Test",
        type=DataSourceType.SQLITE,
        connection_config={"database_path": ":memory:"},
    )
    ds = SQLDataSource(metadata)

    # Bypass SQLDataSource.connect() to keep the in-memory DB alive across connections.
    ds.engine = engine
    ds._inspector = inspect(engine)
    ds._metadata_obj = MetaData()
    ds._connected = True

    yield ds
    ds.disconnect()


def test_sqlite_datasource_schema_and_query(sqlite_ds):
    tables = sqlite_ds.get_tables()
    table_names = {t.name for t in tables}
    assert {"customers", "orders"} <= table_names

    result = sqlite_ds.execute_query(
        """
        SELECT c.city, SUM(o.amount) AS total_amount
        FROM customers c
        JOIN orders o ON o.customer_id = c.id
        GROUP BY c.city
        ORDER BY total_amount DESC
        """,
        limit=1000,
    )
    assert result.success is True
    assert result.row_count == 2
    assert set(result.columns) == {"city", "total_amount"}
    assert result.data[0]["city"] in {"Beijing", "Shanghai"}


def test_sqlite_datasource_parameterized_query(sqlite_ds):
    result = sqlite_ds.execute_query(
        "SELECT customer_name FROM customers WHERE city = :city ORDER BY id",
        params={"city": "Beijing"},
    )
    assert result.success is True
    assert [r["customer_name"] for r in result.data] == ["Alice", "Carol"]


def test_execute_sql_tool_runs_query_and_returns_columns(sqlite_ds):
    from backend.agents.tools.datasource_manager import set_datasource_handler
    from backend.agents.tools.sql_tools import execute_sql

    set_datasource_handler(101, sqlite_ds)

    payload = execute_sql.invoke({
        "datasource_id": 101,
        "sql": "SELECT city, COUNT(*) AS order_count FROM orders o JOIN customers c ON o.customer_id=c.id GROUP BY city ORDER BY order_count DESC",
        "limit": 1000,
    })
    body = json.loads(payload)
    assert body["success"] is True
    assert body["row_count"] == 2
    assert set(body["columns"]) == {"city", "order_count"}


def test_validate_sql_tool_reports_syntax_errors(sqlite_ds):
    from backend.agents.tools.datasource_manager import set_datasource_handler
    from backend.agents.tools.sql_tools import validate_sql

    set_datasource_handler(102, sqlite_ds)

    bad = json.loads(validate_sql.invoke({"datasource_id": 102, "sql": "SELEC * FROM customers"}))
    assert bad["valid"] is False
    assert bad.get("error_message")

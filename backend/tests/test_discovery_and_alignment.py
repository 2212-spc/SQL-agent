import json
import shutil
from pathlib import Path

import pytest


pytest.importorskip("duckdb")


def _write_csv(path: Path, header: str, rows: list[str]) -> None:
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")


def test_discover_and_register_datasources_under_uploads():
    from backend.agents.tools.datasource_manager import clear_datasource_cache, get_all_datasource_ids
    from backend.agents.tools.discovery_tools import discover_and_register_datasources, get_catalog_snapshot

    base = Path("uploads") / ".pytest_discovery"
    if base.exists():
        shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True, exist_ok=True)

    try:
        orders_csv = base / "orders.csv"
        _write_csv(
            orders_csv,
            "order_id,customer_id,amount",
            ["1,1,120.0", "2,2,80.0", "3,3,200.0"],
        )

        customers_csv = base / "customers.csv"
        _write_csv(
            customers_csv,
            "id,customer_name,city",
            ["1,Alice,Beijing", "2,Bob,Shanghai", "3,Carol,Shenzhen"],
        )

        before = set(get_all_datasource_ids())
        body = json.loads(
            discover_and_register_datasources.invoke(
                {"directory": str(base), "recursive": False, "max_files": 10, "bootstrap": False}
            )
        )
        assert body["success"] is True
        assert len(body["registered"]) >= 2

        after = set(get_all_datasource_ids())
        assert len(after - before) >= 2

        catalog = json.loads(get_catalog_snapshot.invoke({}))
        assert "entries" in catalog
        assert any(e.get("origin") == "discovery" for e in catalog["entries"])
    finally:
        clear_datasource_cache()
        shutil.rmtree(base, ignore_errors=True)


def test_cross_source_schema_includes_alignment_views_and_join_suggestions(tmp_path):
    from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
    from backend.adapters.csv_datasource import CSVDataSource
    from backend.adapters.sql_datasource import SQLDataSource
    from backend.agents.tools.datasource_manager import set_datasource_handler, clear_datasource_cache
    from backend.agents.tools.cross_source_tools import get_cross_source_schema

    orders_csv = tmp_path / "orders.csv"
    _write_csv(
        orders_csv,
        "order_id,customer_id,amount",
        ["1,1,120.0", "2,1,80.0", "3,2,200.0", "4,3,50.0"],
    )

    csv_md = DataSourceMetadata(
        id="csv_orders",
        name="CSV Orders",
        type=DataSourceType.CSV,
        connection_config={"file_path": str(orders_csv), "table_name": "orders", "auto_detect": True, "has_header": True},
    )
    csv_ds = CSVDataSource(csv_md)
    csv_ds.connect()

    sqlite_md = DataSourceMetadata(
        id="sqlite_customers",
        name="SQLite Customers",
        type=DataSourceType.SQLITE,
        connection_config={"database_path": ":memory:"},
    )
    sqlite_ds = SQLDataSource(sqlite_md)
    sqlite_ds.connect()
    sqlite_ds.execute_query("CREATE TABLE customers (id INTEGER PRIMARY KEY, customer_name TEXT)")
    sqlite_ds.execute_query("INSERT INTO customers(id, customer_name) VALUES (1,'Alice'),(2,'Bob'),(3,'Carol')")

    try:
        set_datasource_handler(1, csv_ds, bootstrap=False)
        set_datasource_handler(2, sqlite_ds, bootstrap=False)

        body = json.loads(get_cross_source_schema.invoke({"datasource_ids": [1, 2]}))
        assert "alignment_views" in body
        assert "ds1_orders" in body["alignment_views"]
        assert body["alignment_views"]["ds1_orders"]["view"].endswith("__norm")

        # join_suggestions should prefer __norm columns when overlap is high
        js = "\n".join(body.get("join_suggestions") or [])
        assert "__norm" in js
    finally:
        clear_datasource_cache()

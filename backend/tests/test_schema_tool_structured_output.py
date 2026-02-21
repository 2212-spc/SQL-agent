import json
from pathlib import Path

import pytest


pytest.importorskip("duckdb")


def _write_csv(path: Path, header: str, rows: list[str]) -> None:
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")


def test_get_datasource_schema_returns_structured_tables(tmp_path):
    from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
    from backend.adapters.csv_datasource import CSVDataSource
    from backend.agents.tools.datasource_manager import set_datasource_handler, clear_datasource_cache
    from backend.agents.tools.schema_tools import get_datasource_schema

    try:
        orders_csv = tmp_path / "orders.csv"
        _write_csv(
            orders_csv,
            "order_id,customer_id,amount,order_date",
            [
                "1,10,120.5,2024-01-01",
                "2,11,80.0,2024-01-02",
            ],
        )

        metadata = DataSourceMetadata(
            id="csv_orders",
            name="CSV Orders",
            type=DataSourceType.CSV,
            connection_config={"file_path": str(orders_csv), "table_name": "orders", "auto_detect": True},
        )
        ds = CSVDataSource(metadata)
        ds.connect()
        set_datasource_handler(1, ds, bootstrap=False)

        body = json.loads(get_datasource_schema.invoke({"datasource_id": 1, "query": "amount"}))
        assert "schema" in body
        assert "tables" in body
        assert isinstance(body["tables"], list)
        assert body["table_count"] >= 1

        t = next((x for x in body["tables"] if x.get("name") == "orders"), None)
        assert t is not None
        assert any(c.get("name") == "amount" for c in (t.get("columns") or []))
    finally:
        clear_datasource_cache()


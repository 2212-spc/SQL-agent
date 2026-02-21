import pytest

pytest.importorskip("duckdb")

from pathlib import Path

from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
from backend.adapters.csv_datasource import CSVDataSource
from backend.modules.data_pipeline.bootstrap import bootstrap_datasource


def _make_csv_ds(tmp_path: Path, datasource_id: int, csv_path: Path) -> CSVDataSource:
    meta = DataSourceMetadata(
        id=str(datasource_id),
        name=f"ds_{datasource_id}",
        type=DataSourceType.CSV,
        connection_config={"file_path": str(csv_path), "has_header": True, "auto_detect": True},
    )
    ds = CSVDataSource(meta)
    ds.connect()
    return ds


def test_bootstrap_builds_bm25_and_value_indexes(tmp_path):
    csv_path = Path(__file__).resolve().parent / "test_data" / "sales.csv"
    ds_id = 9101
    ds = _make_csv_ds(tmp_path, ds_id, csv_path)

    # Use isolated terminology/few-shot instances to avoid writing to repo-level persistence.
    from backend.modules.rag.terminology import TerminologyService
    from backend.modules.rag.few_shot import FewShotService

    local_terms = TerminologyService(persist_path=str(tmp_path / "terminology_data"))
    local_few_shot = FewShotService(persist_path=str(tmp_path / "few_shot_data"))

    res = bootstrap_datasource(
        ds_id,
        ds,
        terminology_service=local_terms,
        few_shot_service=local_few_shot,
        enable_value_linking_cells=False,
    )

    assert res.table_count >= 1
    assert res.bm25_indexed is True
    assert res.value_indexed is True

    # BM25 should be able to retrieve the main table from a generic query.
    from backend.modules.rag.bm25_retriever import bm25_retriever

    bm25 = bm25_retriever.retrieve(ds_id, "销售额 城市", top_k=5)
    assert bm25 and any(r.get("table_name") == "sales" for r in bm25)

    # Value retriever should surface sample values (e.g. 北京) from the CSV schema samples.
    from backend.modules.rag.value_retriever import value_retriever

    values = value_retriever.retrieve(ds_id, "北京", top_k=10, include_scores=True)
    assert values, "expected value linking results after bootstrap indexing"
    assert any("北京" in (v.get("value_str") or "") for v in values)


def test_bootstrap_injects_placeholder_terms(tmp_path):
    csv_path = Path(__file__).resolve().parent / "test_data" / "sales.csv"
    ds_id = 9102
    ds = _make_csv_ds(tmp_path, ds_id, csv_path)

    from backend.modules.rag.terminology import TerminologyService
    from backend.modules.rag.few_shot import FewShotService

    local_terms = TerminologyService(persist_path=str(tmp_path / "terminology_data"))
    local_few_shot = FewShotService(persist_path=str(tmp_path / "few_shot_data"))

    res = bootstrap_datasource(
        ds_id,
        ds,
        terminology_service=local_terms,
        few_shot_service=local_few_shot,
        enable_value_linking_cells=False,
    )

    # Should add at least amount/date placeholder overrides (depending on inferred columns).
    assert res.terminology_terms_added >= 1

    hint = local_terms.get_sql_hint("销售额", datasource_id=ds_id)
    assert hint is not None
    assert "SUM" in hint.upper()


def test_few_shot_and_terminology_degrade_lexical_when_no_vector_store(tmp_path):
    from backend.modules.rag.few_shot import FewShotService
    from backend.modules.rag.terminology import TerminologyService

    fs = FewShotService(persist_path=str(tmp_path / "few_shot_data"))
    fs.vector_store = None  # force degraded mode
    fs.add_example("统计各城市销售额", "SELECT city, SUM(amount) AS total_amount FROM sales GROUP BY city", datasource_id=1)

    got = fs.retrieve("城市 销售额", k=1, datasource_id=1)
    assert got and got[0]["sql"].lower().startswith("select")

    terms = TerminologyService(persist_path=str(tmp_path / "terminology_data"))
    terms.vector_store = None  # force degraded mode
    terms.add_term("销售额", "销售金额总和", sql_expression="SUM(total_amount)", datasource_id=1)
    rel = terms.retrieve("销售额", k=1, datasource_id=1)
    assert rel and rel[0].get("term") == "销售额"


def test_vector_store_manager_returns_none_when_embeddings_missing(monkeypatch):
    from backend.modules.rag.vector_store import vector_store_manager

    monkeypatch.setattr(vector_store_manager, "_embeddings", None, raising=False)
    monkeypatch.setattr(vector_store_manager, "persist_directory", None, raising=False)

    assert vector_store_manager.get_vector_store("any") is None


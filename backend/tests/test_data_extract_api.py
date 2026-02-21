import os
import pytest

# 这些测试依赖本地服务已启动（默认 http://localhost:8000）。
# 为避免在未启动服务的环境中误失败，默认跳过；需要显式开启：
#   set RUN_SQLBOT_API_TESTS=1
if os.getenv("RUN_SQLBOT_API_TESTS", "").strip().lower() not in {"1", "true", "yes", "on"}:
    pytest.skip(
        "API integration tests disabled; set RUN_SQLBOT_API_TESTS=1 and start server",
        allow_module_level=True,
    )

import requests
import json
from pathlib import Path

BASE_URL = "http://localhost:8000"

def test_extract_api_flow():
    # 启动服务后运行此测试
    health = requests.get(f"{BASE_URL}/api/export/health", timeout=5)
    assert health.status_code == 200

    # 上传CSV
    data_dir = Path(__file__).parent / "test_data"
    csv_file = data_dir / "sales.csv"
    with open(csv_file, "rb") as f:
        resp = requests.post(f"{BASE_URL}/api/upload/csv", files={"file": ("sales.csv", f, "text/csv")}, timeout=30)
    assert resp.status_code == 200
    datasource_id = resp.json()["datasource_id"]

    # 创建对话
    resp = requests.post(f"{BASE_URL}/api/chat/start", json={"datasource_id": datasource_id, "chat_title": "智能取数测试"}, timeout=10)
    assert resp.status_code == 200
    chat_id = resp.json()["chat_id"]

    # 问数以便有可用的查询结果
    question = "请统计每个产品的总销售额，按销售额从高到低排序"
    resp = requests.post(f"{BASE_URL}/api/chat/message/{chat_id}", json={"datasource_id": datasource_id, "question": question}, timeout=120)
    assert resp.status_code == 200

    # 智能取数（JSON）
    resp = requests.post(f"{BASE_URL}/api/chat/extract/{chat_id}", json={"question": question, "format": "json"}, timeout=30)
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["format"] == "json"

    # 智能取数下载（CSV）
    resp = requests.get(f"{BASE_URL}/api/chat/extract/{chat_id}/download", params={"question": question, "format": "csv"}, timeout=30)
    assert resp.status_code == 200
    cd = resp.headers.get("Content-Disposition", "")
    cd.encode("ascii")
    assert "filename*=" in cd

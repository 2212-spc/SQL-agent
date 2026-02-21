import os
import sys
from pathlib import Path

import pytest

# 项目根目录（langgraph_sqlbot）
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Ensure pytest temp dirs are created under the workspace (some sandboxed envs deny access to user temp).
_LOCAL_TMP = Path(__file__).resolve().parent / ".tmp"
_LOCAL_TMP.mkdir(parents=True, exist_ok=True)
os.environ["TMP"] = str(_LOCAL_TMP)
os.environ["TEMP"] = str(_LOCAL_TMP)
os.environ["TMPDIR"] = str(_LOCAL_TMP)
try:
    import tempfile
    tempfile.tempdir = str(_LOCAL_TMP)
except Exception:
    pass

# 先加载 .env，这样写在 .env 里的 OPENAI_API_KEY 会被读到
try:
    from dotenv import load_dotenv
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        load_dotenv(env_file)
except Exception:
    pass

if not os.environ.get("OPENAI_API_KEY") and not os.environ.get("DF_API_KEY"):
    os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("SECRET_KEY", "test-secret")


def _is_openai_key_valid():
    """True if OPENAI_API_KEY looks like a real key (not placeholder)."""
    key = os.environ.get("OPENAI_API_KEY", "") or os.environ.get("DF_API_KEY", "")
    return bool(key and key.strip() and key != "test-key")


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "requires_openai: mark test as requiring valid OPENAI_API_KEY (skip when key is missing or placeholder)",
    )


@pytest.fixture
def tmp_path(request) -> Path:
    """
    Workspace-local tmp path.

    Some sandboxed Windows envs deny access to the default user temp directory and/or deny deletion.
    We provide a deterministic tmp dir under `backend/tests/.tmp/` and intentionally do not delete it.
    """
    base = _LOCAL_TMP / "cases"
    base.mkdir(parents=True, exist_ok=True)
    path = base / request.node.name
    path.mkdir(parents=True, exist_ok=True)
    return path


def pytest_collection_modifyitems(config, items):
    """Skip tests marked requires_openai when OPENAI_API_KEY is not valid."""
    if _is_openai_key_valid():
        return
    skip = pytest.mark.skip(reason="OPENAI_API_KEY not set or is placeholder; set real key to run")
    for item in items:
        if "requires_openai" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _clear_datasource_cache():
    """
    Ensure global datasource caches (tools + cross-source engine) don't leak between tests.
    """
    from backend.agents.tools.datasource_manager import clear_datasource_cache
    from backend.agents.tools.cross_source_tools import close_unified_engine

    clear_datasource_cache()
    close_unified_engine()
    yield
    close_unified_engine()
    clear_datasource_cache()

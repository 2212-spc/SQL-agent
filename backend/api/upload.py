"""
文件上传API

改进（使用新的DataSourceInterface）：
1. 使用CSVDataSource替代CSVHandler
2. 支持DuckDB强大的SQL查询能力
3. 统一的数据源接口
"""
import asyncio
import logging
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, File, UploadFile, HTTPException, Depends, BackgroundTasks
from sqlmodel import Session, select

from backend.core.config import settings
from backend.core.database import get_session
from backend.models.chat_models import Datasource
from backend.schemas.datasource import CSVUploadResponse, DatasourceResponse
from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
from backend.adapters.csv_datasource import CSVDataSource
from backend.agents.tools import set_datasource_handler
from backend.modules.data_pipeline.bootstrap import bootstrap_datasource
from backend.api.auth import require_sqlbot_api_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/upload", tags=["Upload"], dependencies=[Depends(require_sqlbot_api_key)])


@router.post("/csv", response_model=CSVUploadResponse)
async def upload_csv(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
) -> CSVUploadResponse:
    """
    上传CSV文件

    Args:
        file: CSV文件
        session: 数据库会话

    Returns:
        上传响应，包含数据源ID和数据预览
    """
    # 验证文件类型
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are allowed")

    # 验证文件大小
    file_content = await file.read()
    if len(file_content) > settings.CSV_MAX_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File size exceeds limit ({settings.CSV_MAX_SIZE} bytes)"
        )

    try:
        # 保存文件
        settings.CSV_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        filepath = settings.CSV_UPLOAD_DIR / file.filename
        with open(filepath, "wb") as f:
            f.write(file_content)

        # 保存到数据库（先保存以获得ID）
        datasource_db = Datasource(
            name=file.filename.replace(".csv", ""),
            type="csv",
            file_path=str(filepath),
            config="{}"
        )
        session.add(datasource_db)
        session.commit()
        session.refresh(datasource_db)

        # 创建DataSource元数据（DuckDB会自动检测编码）
        ds_metadata = DataSourceMetadata(
            id=str(datasource_db.id),
            name=datasource_db.name,
            type=DataSourceType.CSV,
            connection_config={
                "file_path": str(filepath),
                "has_header": True,
                "auto_detect": True,  # 自动检测编码、分隔符等
            }
        )

        # 创建CSVDataSource实例（基于DuckDB）
        csv_datasource = CSVDataSource(ds_metadata)
        csv_datasource.connect()

        # 获取Schema和统计信息
        tables = csv_datasource.get_tables()
        if tables:
            table = tables[0]
            rows = table.row_count or 0
            columns = len(table.columns)
        else:
            rows = 0
            columns = 0
        
        def _bootstrap_rag():
            try:
                bootstrap_datasource(datasource_db.id, csv_datasource)
            except Exception as e:
                logger.warning(f"Datasource bootstrap failed: {e}")

        background_tasks.add_task(_bootstrap_rag)

        # 获取预览数据
        preview_result = csv_datasource.get_sample_data(
            tables[0].name if tables else "data",
            limit=settings.CSV_PREVIEW_ROWS
        )
        preview = preview_result.data if preview_result.success else []

        # 缓存处理器以供后续使用（避免阻塞：bootstrap 已在 background task 里执行）
        set_datasource_handler(datasource_db.id, csv_datasource, bootstrap=False)

        logger.info(f"CSV uploaded with DuckDB: {file.filename}, datasource_id={datasource_db.id}")

        return CSVUploadResponse(
            datasource_id=datasource_db.id,
            filename=file.filename,
            filepath=str(filepath),
            rows=rows,
            columns=columns,
            file_size=len(file_content),
            preview=preview
        )

    except Exception as e:
        logger.error(f"Upload error: {e}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@router.get("/datasource/{datasource_id}")
async def get_datasource_info(
    datasource_id: int,
    session: Session = Depends(get_session)
) -> DatasourceResponse:
    """
    获取数据源信息

    Args:
        datasource_id: 数据源ID
        session: 数据库会话

    Returns:
        数据源详细信息
    """
    datasource = session.get(Datasource, datasource_id)
    if not datasource:
        raise HTTPException(status_code=404, detail="Datasource not found")

    return DatasourceResponse(
        id=datasource.id,
        name=datasource.name,
        type=datasource.type,
        config=datasource.get_config(),
        description=datasource.description,
        created_at=datasource.created_at,
        updated_at=datasource.updated_at,
    )


@router.get("/datasource/{datasource_id}/preview")
async def get_datasource_preview(
    datasource_id: int,
    rows: int = settings.CSV_PREVIEW_ROWS
) -> dict:
    """
    获取数据源的数据预览（使用新的DataSourceInterface）

    Args:
        datasource_id: 数据源ID
        rows: 预览行数

    Returns:
        数据预览和列信息
    """
    # 从缓存获取处理器
    from backend.agents.tools import get_datasource_handler

    datasource = get_datasource_handler(datasource_id)
    if not datasource:
        raise HTTPException(status_code=404, detail="Datasource not found or not loaded")

    try:
        # 获取表Schema
        tables = datasource.get_tables()
        if not tables:
            raise HTTPException(status_code=404, detail="No tables found in datasource")
        
        table = tables[0]
        
        # 获取预览数据
        preview_result = datasource.get_sample_data(table.name, limit=rows)
        
        return {
            "datasource_id": datasource_id,
            "name": table.display_name or table.name,
            "rows": table.row_count,
            "columns": len(table.columns),
            "column_names": [col.name for col in table.columns],
            "column_types": {col.name: col.data_type.value for col in table.columns},
            "sample_data": preview_result.data if preview_result.success else [],
            "column_info": [col.to_dict() for col in table.columns],
        }
    except Exception as e:
        logger.error(f"Preview error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get preview: {str(e)}")


@router.delete("/datasource/{datasource_id}")
async def delete_datasource(
    datasource_id: int,
    session: Session = Depends(get_session)
):
    """
    删除数据源（清理DataSource连接）

    Args:
        datasource_id: 数据源ID
        session: 数据库会话
    """
    datasource = session.get(Datasource, datasource_id)
    if not datasource:
        raise HTTPException(status_code=404, detail="Datasource not found")

    try:
        # 删除文件
        if datasource.file_path:
            file_path = Path(datasource.file_path)
            if file_path.exists():
                file_path.unlink()

        # 删除数据库记录
        session.delete(datasource)
        session.commit()

        # 清除缓存（断开连接）
        from backend.agents.tools import get_datasource_handler
        ds = get_datasource_handler(datasource_id)
        if ds:
            try:
                ds.disconnect()
            except Exception as e:
                logger.warning(f"Error disconnecting datasource: {e}")
        
        # 从缓存移除
        from backend.agents.tools import _datasource_cache
        if datasource_id in _datasource_cache:
            del _datasource_cache[datasource_id]

        logger.info(f"Datasource deleted: {datasource_id}")
        return {"message": "Datasource deleted successfully"}

    except Exception as e:
        logger.error(f"Delete error: {e}")
        raise HTTPException(status_code=500, detail=f"Delete failed: {str(e)}")

"""
CSV导出API

提供两种导出模式：
1. 从聊天记录导出 - 导出已执行查询的结果
2. 即时SQL导出 - 执行SQL并直接导出CSV

参考SQLBot的设计：
- apps/chat/api/chat.py: 记录导出
- 增强功能：更完善的配置、审计日志、限流等
"""

import io
import logging
import json
from typing import Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Body, Header
from fastapi.responses import StreamingResponse, JSONResponse
from sqlmodel import Session, select
from pydantic import BaseModel, Field

from backend.core.database import get_session
from backend.models.chat_models import Chat, ChatRecord
from backend.agents.tools import get_datasource_handler
from backend.utils.csv_export import (
    CSVExportConfig,
    CSVEncoding,
    CSVDelimiter,
    NullHandling,
    DateTimeFormat,
    CSVGenerator,
    create_csv_streaming_response,
    convert_query_result_to_export_data,
    merge_chart_columns_mapping,
)
from backend.utils.excel_export import (
    ExcelExportConfig,
    export_to_excel,
    is_excel_export_available,
)
from backend.api.auth import require_sqlbot_api_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/export", tags=["Export"], dependencies=[Depends(require_sqlbot_api_key)])

# 配置
MAX_EXPORT_ROWS = 100000  # 默认最大导出行数


# ==================== Request/Response Schemas ====================

class ExportConfigRequest(BaseModel):
    """导出配置请求"""
    encoding: Optional[str] = Field(default="utf-8-sig", description="编码格式")
    delimiter: Optional[str] = Field(default=",", description="分隔符")
    null_handling: Optional[str] = Field(default="empty", description="空值处理方式")
    datetime_format: Optional[str] = Field(default="%Y-%m-%d %H:%M:%S", description="日期时间格式")
    stringify_large_integers: Optional[bool] = Field(default=True, description="大整数转字符串")
    max_rows: Optional[int] = Field(default=MAX_EXPORT_ROWS, description="最大导出行数", le=MAX_EXPORT_ROWS)
    use_display_names: Optional[bool] = Field(default=True, description="使用图表显示名称")


class SQLExportRequest(BaseModel):
    """SQL导出请求"""
    sql: str = Field(..., description="SQL查询语句")
    config: Optional[ExportConfigRequest] = Field(default=None, description="导出配置")


class ExportStatusResponse(BaseModel):
    """导出状态响应"""
    success: bool
    row_count: int = 0
    column_count: int = 0
    file_size_bytes: int = 0
    execution_time_ms: float = 0.0
    warnings: list = []


# ==================== 辅助函数 ====================

def _build_csv_config(config_req: Optional[ExportConfigRequest] = None) -> CSVExportConfig:
    """
    构建CSV导出配置

    Args:
        config_req: 配置请求对象

    Returns:
        CSVExportConfig: CSV导出配置
    """
    config = CSVExportConfig()

    if not config_req:
        return config

    # 编码
    try:
        config.encoding = CSVEncoding(config_req.encoding)
    except ValueError:
        valid = [e.value for e in CSVEncoding]
        raise HTTPException(
            status_code=400,
            detail=f"不支持的编码: {config_req.encoding}。支持: {valid}"
        )

    # 分隔符
    delimiter_mapping = {
        ",": CSVDelimiter.COMMA,
        "\t": CSVDelimiter.TAB,
        ";": CSVDelimiter.SEMICOLON,
        "|": CSVDelimiter.PIPE,
        "comma": CSVDelimiter.COMMA,
        "tab": CSVDelimiter.TAB,
        "semicolon": CSVDelimiter.SEMICOLON,
        "pipe": CSVDelimiter.PIPE,
    }
    config.delimiter = delimiter_mapping.get(config_req.delimiter, CSVDelimiter.COMMA)

    # 空值处理
    try:
        config.null_handling = NullHandling(config_req.null_handling)
    except ValueError:
        config.null_handling = NullHandling.EMPTY

    # 日期时间格式（自定义格式字符串）
    try:
        # 尝试匹配预定义格式
        for fmt in DateTimeFormat:
            if fmt.value == config_req.datetime_format:
                config.datetime_format = fmt
                break
        else:
            # 使用自定义格式（这里简化处理，实际需要扩展DateTimeFormat）
            config.datetime_format = DateTimeFormat.FRIENDLY
    except:
        config.datetime_format = DateTimeFormat.FRIENDLY

    # 其他配置
    config.stringify_large_integers = config_req.stringify_large_integers
    if config_req.max_rows:
        config.max_rows = min(config_req.max_rows, MAX_EXPORT_ROWS)

    return config


def _log_export_operation(
    session: Session,
    operation_type: str,
    datasource_id: int,
    record_id: Optional[int],
    row_count: int,
    success: bool,
    error: Optional[str] = None,
):
    """
    记录导出操作（审计日志）

    Args:
        session: 数据库会话
        operation_type: 操作类型 (record_export / sql_export)
        datasource_id: 数据源ID
        record_id: 记录ID（如果是从记录导出）
        row_count: 导出行数
        success: 是否成功
        error: 错误信息
    """
    # 这里可以扩展为写入专门的审计表
    # 目前简化为日志记录
    log_data = {
        "operation": operation_type,
        "datasource_id": datasource_id,
        "record_id": record_id,
        "row_count": row_count,
        "success": success,
        "error": error,
        "timestamp": datetime.utcnow().isoformat(),
    }
    logger.info(f"Export operation: {json.dumps(log_data)}")


# ==================== API端点 ====================

@router.get("/chat/record/{record_id}/csv")
async def export_chat_record_csv(
    record_id: int,
    session: Session = Depends(get_session),
    encoding: Optional[str] = Query(default="utf-8-sig", description="编码格式"),
    delimiter: Optional[str] = Query(default=",", description="分隔符"),
    use_display_names: bool = Query(default=True, description="使用图表显示名称"),
    max_rows: int = Query(default=MAX_EXPORT_ROWS, le=MAX_EXPORT_ROWS, description="最大导出行数"),
) -> StreamingResponse:
    """
    从聊天记录导出CSV

    Args:
        record_id: 记录ID
        encoding: 编码格式 (utf-8-sig, utf-8, gbk)
        delimiter: 分隔符 (comma, tab, semicolon, pipe 或直接传符号)
        use_display_names: 是否使用图表配置中的显示名称
        max_rows: 最大导出行数

    Returns:
        StreamingResponse: CSV文件流
    """
    start_time = datetime.now()

    try:
        # 获取记录
        record = session.get(ChatRecord, record_id)
        if not record:
            raise HTTPException(status_code=404, detail="记录不存在")

        # 检查状态
        if record.status != "completed":
            raise HTTPException(status_code=400, detail=f"记录状态为{record.status}，无法导出")

        # 获取结果数据
        result_data = record.get_result_data()
        if not result_data:
            raise HTTPException(status_code=400, detail="该记录没有查询结果")

        # 解析数据（支持两种格式）
        if isinstance(result_data, list):
            # 格式1: 直接是数据列表
            data = result_data
            columns = list(data[0].keys()) if data else []
        elif isinstance(result_data, dict):
            # 格式2: {data: [...], columns: [...]}
            data = result_data.get("data", [])
            columns = result_data.get("columns", [])
        else:
            raise HTTPException(status_code=400, detail="查询结果格式无效")

        if not data:
            raise HTTPException(status_code=400, detail="查询结果为空")

        # 构建配置
        config_req = ExportConfigRequest(
            encoding=encoding,
            delimiter=delimiter,
            max_rows=max_rows,
            use_display_names=use_display_names,
        )
        config = _build_csv_config(config_req)

        # 如果需要使用显示名称，从图表配置中提取列名映射
        if use_display_names:
            chart_config = record.get_chart_config()
            if chart_config:
                column_mapping = merge_chart_columns_mapping(chart_config)
                if column_mapping:
                    config.column_mapping = column_mapping

        # 应用行数限制
        if len(data) > config.max_rows:
            data = data[:config.max_rows]

        # 生成文件名
        chat = session.get(Chat, record.chat_id)
        title = chat.title if chat else "export"
        safe_title = "".join(c for c in title if c.isascii() and (c.isalnum() or c in (' ', '-', '_'))).strip()[:30] or "export"
        filename = f"{safe_title}_{record_id}.csv"

        # 创建流式响应
        generator, headers, media_type = create_csv_streaming_response(
            data=data,
            columns=columns,
            filename=filename,
            config=config,
        )

        # 记录导出操作
        execution_time = (datetime.now() - start_time).total_seconds() * 1000
        _log_export_operation(
            session=session,
            operation_type="record_export",
            datasource_id=chat.datasource_id if chat else 0,
            record_id=record_id,
            row_count=len(data),
            success=True,
        )

        # 添加执行时间到header
        headers["X-Execution-Time-Ms"] = str(int(execution_time))

        return StreamingResponse(
            generator,
            media_type=media_type,
            headers=headers
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"CSV导出失败: {e}", exc_info=True)
        # 记录失败
        try:
            _log_export_operation(
                session=session,
                operation_type="record_export",
                datasource_id=0,
                record_id=record_id,
                row_count=0,
                success=False,
                error=str(e),
            )
        except:
            pass
        raise HTTPException(status_code=500, detail=f"导出失败: {str(e)}")


@router.post("/datasource/{datasource_id}/csv")
async def export_sql_result_csv(
    datasource_id: int,
    request: SQLExportRequest,
    session: Session = Depends(get_session),
) -> StreamingResponse:
    """
    执行SQL并导出CSV（即时导出）

    支持DuckDB、CSV文件、SQL数据库等所有数据源

    Args:
        datasource_id: 数据源ID
        request: SQL导出请求

    Returns:
        StreamingResponse: CSV文件流
    """
    start_time = datetime.now()

    try:
        # 获取数据源
        datasource = get_datasource_handler(datasource_id)
        if not datasource:
            raise HTTPException(status_code=404, detail="数据源不存在")

        # 构建配置
        config = _build_csv_config(request.config)

        # 执行SQL查询
        logger.info(f"Executing SQL for export: {request.sql[:100]}...")
        result = datasource.execute_query(request.sql, limit=config.max_rows)

        if not result.success:
            raise HTTPException(
                status_code=400,
                detail=f"SQL执行失败: {result.error_message}"
            )

        if not result.data:
            raise HTTPException(status_code=400, detail="查询结果为空")

        # 生成文件名
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"export_ds{datasource_id}_{timestamp}.csv"

        # 创建流式响应
        generator, headers, media_type = create_csv_streaming_response(
            data=result.data,
            columns=result.columns,
            filename=filename,
            config=config,
        )

        # 记录导出操作
        execution_time = (datetime.now() - start_time).total_seconds() * 1000
        _log_export_operation(
            session=session,
            operation_type="sql_export",
            datasource_id=datasource_id,
            record_id=None,
            row_count=result.row_count,
            success=True,
        )

        # 添加额外的header
        headers["X-Query-Execution-Time-Ms"] = str(int(result.execution_time_ms))
        headers["X-Total-Execution-Time-Ms"] = str(int(execution_time))
        # 注意：HTTP头只支持ASCII，中文需要URL编码
        import urllib.parse
        headers["X-SQL-Query"] = urllib.parse.quote(request.sql[:200])

        return StreamingResponse(
            generator,
            media_type=media_type,
            headers=headers
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"SQL导出失败: {e}", exc_info=True)
        # 记录失败
        try:
            _log_export_operation(
                session=session,
                operation_type="sql_export",
                datasource_id=datasource_id,
                record_id=None,
                row_count=0,
                success=False,
                error=str(e),
            )
        except:
            pass
        raise HTTPException(status_code=500, detail=f"导出失败: {str(e)}")


@router.get("/chat/message/{chat_id}/last/csv")
async def export_last_message_csv(
    chat_id: int,
    session: Session = Depends(get_session),
    encoding: Optional[str] = Query(default="utf-8-sig"),
    delimiter: Optional[str] = Query(default=","),
    use_display_names: bool = Query(default=True),
    max_rows: int = Query(default=MAX_EXPORT_ROWS, le=MAX_EXPORT_ROWS),
) -> StreamingResponse:
    """
    导出对话中最后一条成功的消息结果

    Args:
        chat_id: 对话ID
        其他参数同 export_chat_record_csv

    Returns:
        StreamingResponse: CSV文件流
    """
    try:
        # 查找最后一条成功的记录
        statement = select(ChatRecord).where(
            ChatRecord.chat_id == chat_id,
            ChatRecord.status == "completed",
            ChatRecord.result_data.isnot(None)
        ).order_by(ChatRecord.completed_at.desc())

        record = session.exec(statement).first()

        if not record:
            raise HTTPException(status_code=404, detail="该对话中没有可导出的结果")

        # 重定向到记录导出
        return await export_chat_record_csv(
            record_id=record.id,
            session=session,
            encoding=encoding,
            delimiter=delimiter,
            use_display_names=use_display_names,
            max_rows=max_rows,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"导出失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"导出失败: {str(e)}")


@router.get("/health")
async def export_health_check():
    """
    导出服务健康检查

    Returns:
        服务状态
    """
    return {
        "service": "csv_export",
        "status": "healthy",
        "max_export_rows": MAX_EXPORT_ROWS,
        "supported_encodings": [e.value for e in CSVEncoding],
        "supported_delimiters": [d.value for d in CSVDelimiter],
        "excel_available": is_excel_export_available(),
    }


@router.get("/chat/record/{record_id}/xlsx")
async def export_chat_record_xlsx(
    record_id: int,
    session: Session = Depends(get_session),
    use_display_names: bool = Query(default=True, description="使用图表显示名称"),
    max_rows: int = Query(default=MAX_EXPORT_ROWS, le=MAX_EXPORT_ROWS, description="最大导出行数"),
) -> StreamingResponse:
    """
    从聊天记录导出Excel (.xlsx)

    Args:
        record_id: 记录ID
        use_display_names: 是否使用图表配置中的显示名称
        max_rows: 最大导出行数

    Returns:
        StreamingResponse: Excel文件流
    """
    if not is_excel_export_available():
        raise HTTPException(
            status_code=501,
            detail="Excel导出不可用，请安装 openpyxl: pip install openpyxl"
        )

    try:
        record = session.get(ChatRecord, record_id)
        if not record:
            raise HTTPException(status_code=404, detail="记录不存在")
        if record.status != "completed":
            raise HTTPException(status_code=400, detail=f"记录状态为{record.status}，无法导出")

        result_data = record.get_result_data()
        if not result_data:
            raise HTTPException(status_code=400, detail="该记录没有查询结果")

        if isinstance(result_data, list):
            data = result_data
            columns = list(data[0].keys()) if data else []
        elif isinstance(result_data, dict):
            data = result_data.get("data", [])
            columns = result_data.get("columns", [])
        else:
            raise HTTPException(status_code=400, detail="查询结果格式无效")

        if not data:
            raise HTTPException(status_code=400, detail="查询结果为空")

        # Build column mapping from chart config
        column_mapping = None
        if use_display_names:
            chart_config = record.get_chart_config()
            if chart_config:
                column_mapping = merge_chart_columns_mapping(chart_config) or None

        config = ExcelExportConfig(
            max_rows=max_rows,
            column_mapping=column_mapping,
        )

        content, result = export_to_excel(data, columns=columns, config=config)
        if not result.success:
            raise HTTPException(status_code=500, detail=f"Excel导出失败: {result.error_message}")

        # Generate filename
        chat = session.get(Chat, record.chat_id)
        title = chat.title if chat else "export"
        safe_title = "".join(c for c in title if c.isascii() and (c.isalnum() or c in (' ', '-', '_'))).strip()[:30] or "export"
        filename = f"{safe_title}_{record_id}.xlsx"

        import urllib.parse
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"; filename*=UTF-8\'\'{urllib.parse.quote(filename)}',
            "X-Total-Rows": str(result.row_count),
        }

        _log_export_operation(
            session=session,
            operation_type="record_export_xlsx",
            datasource_id=chat.datasource_id if chat else 0,
            record_id=record_id,
            row_count=result.row_count,
            success=True,
        )

        return StreamingResponse(
            io.BytesIO(content),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers=headers,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Excel导出失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"导出失败: {str(e)}")


@router.post("/preview")
async def preview_export_config(
    data_sample: list = Body(..., description="数据样本（前几行）"),
    config: Optional[ExportConfigRequest] = Body(default=None, description="导出配置"),
) -> JSONResponse:
    """
    预览导出效果（用于前端配置验证）

    Args:
        data_sample: 数据样本
        config: 导出配置

    Returns:
        预览结果
    """
    try:
        if not data_sample:
            raise HTTPException(status_code=400, detail="数据样本不能为空")

        # 构建配置
        csv_config = _build_csv_config(config)

        # 生成CSV
        generator = CSVGenerator(csv_config)
        csv_text = generator.generate_full(data_sample)

        # 计算统计信息
        lines = csv_text.split('\n')
        preview_lines = lines[:10]  # 预览前10行

        return JSONResponse({
            "success": True,
            "preview_lines": preview_lines,
            "total_lines": len(lines),
            "encoding": csv_config.encoding.value,
            "delimiter": csv_config.delimiter.value,
            "file_size_bytes": len(csv_text.encode(csv_config.encoding.value)),
            "warnings": generator.get_warnings(),
        })

    except Exception as e:
        logger.error(f"预览失败: {e}")
        return JSONResponse({
            "success": False,
            "error": str(e)
        }, status_code=400)

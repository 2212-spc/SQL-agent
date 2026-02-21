"""
聊天API
"""
import asyncio
import json
import logging
from datetime import datetime
from typing import AsyncGenerator
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlmodel import Session, select
from pydantic import BaseModel

from backend.core.database import get_session
from backend.models.chat_models import Chat, ChatRecord
from backend.schemas.chat import ChatCreateRequest, ChatStartRequest, ChatResponse, ChatHistory, AnalysisResult
from backend.api.auth import require_sqlbot_api_key
from backend.agents.sqlbot_agent import SQLBotAgent
from backend.agents.sqlbot_agent import OutputMode, DataFormat

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"], dependencies=[Depends(require_sqlbot_api_key)])

# 全局Agent实例
_agent: SQLBotAgent = None


def get_agent() -> SQLBotAgent:
    """获取全局Agent实例"""
    global _agent
    if _agent is None:
        _agent = SQLBotAgent(verbose=True)
    return _agent


@router.post("/start")
async def start_chat(
    request: ChatCreateRequest,
    session: Session = Depends(get_session)
) -> dict:
    """
    创建新的对话（不包含问题）

    Args:
        request: 对话创建请求
        session: 数据库会话

    Returns:
        创建的对话信息
    """
    try:
        # 创建对话
        chat = Chat(
            datasource_id=request.datasource_id,
            title=request.chat_title or f"对话_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        session.add(chat)
        session.commit()
        session.refresh(chat)

        logger.info(f"Chat created: {chat.id}")

        return {
            "chat_id": chat.id,
            "datasource_id": chat.datasource_id,
            "title": chat.title,
            "created_at": chat.created_at.isoformat(),
        }

    except Exception as e:
        logger.error(f"Failed to start chat: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class DataExtractionRequest(BaseModel):
    question: str
    format: str = "json"

class DataExtractionResponse(BaseModel):
    success: bool
    sql: str | None = None
    data: dict | None = None
    format: str


@router.post("/message/{chat_id}")
async def send_message(
    chat_id: int,
    request: ChatStartRequest,
    session: Session = Depends(get_session),
    background_tasks: BackgroundTasks = BackgroundTasks(),
) -> ChatResponse:
    """
    发送消息并获得响应（非流式）

    Args:
        chat_id: 对话ID
        request: 消息请求
        session: 数据库会话

    Returns:
        聊天响应
    """
    # 检查对话是否存在
    chat = session.get(Chat, chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    # 创建对话记录
    record = ChatRecord(
        chat_id=chat_id,
        question=request.question,
        status="processing"
    )
    session.add(record)
    session.commit()
    session.refresh(record)

    try:
        # Load previous conversation context for multi-turn carryover
        conversation_context = None
        prev_statement = (
            select(ChatRecord)
            .where(ChatRecord.chat_id == chat_id)
            .where(ChatRecord.status == "completed")
            .where(ChatRecord.id != record.id)
            .order_by(ChatRecord.created_at.desc())
        )
        prev_record = session.exec(prev_statement).first()
        if prev_record and prev_record.sql:
            conversation_context = {
                "previous_question": prev_record.question,
                "previous_sql": prev_record.sql,
                "previous_summary": prev_record.result_summary or "",
            }

        # 调用Agent
        agent = get_agent()
        start_time = datetime.now()

        result = await agent.run(
            request.datasource_id,
            request.question,
            conversation_context=conversation_context,
        )

        duration = (datetime.now() - start_time).total_seconds() * 1000

        # 更新记录
        record.thinking = result.get("thinking")
        record.result_summary = result.get("final_answer")
        record.status = "completed" if result.get("success") else "error"
        record.error_message = result.get("error")
        record.completed_at = datetime.now()
        record.duration_ms = int(duration)

        # 保存SQL和查询结果数据（用于CSV导出）
        sql_history = result.get("sql_history", [])
        if sql_history:
            # 取最后一个成功执行的SQL
            for sql_entry in reversed(sql_history):
                if sql_entry.get("success"):
                    record.sql = sql_entry.get("sql")
                    break

        # 保存查询结果数据
        query_result_data = result.get("query_result_data")
        if query_result_data:
            record.set_result_data(query_result_data)

        session.add(record)
        session.commit()

        # 更新对话更新时间
        chat.updated_at = datetime.now()
        session.add(chat)
        session.commit()

        logger.info(f"Message processed: chat_id={chat_id}, record_id={record.id}, duration={duration}ms")

        return {
            "chat_id": chat_id,
            "record_id": record.id,  # 新增：返回record_id
            "message": {
                "role": "assistant",
                "content": result.get("final_answer", "无法生成答案"),
                "timestamp": datetime.now().isoformat()
            },
            "status": record.status,
            "error": result.get("error")
        }

    except Exception as e:
        logger.error(f"Message processing error: {e}")
        record.status = "error"
        record.error_message = str(e)
        record.completed_at = datetime.now()
        session.add(record)
        session.commit()

        raise HTTPException(status_code=500, detail=str(e))

@router.post("/extract/{chat_id}")
async def extract_data(
    chat_id: int,
    request: DataExtractionRequest,
    session: Session = Depends(get_session)
) -> DataExtractionResponse:
    """
    Extract data from a chat - uses cached results when available.

    Priority:
    1. Try to find cached result from latest ChatRecord with matching question
    2. Fall back to re-running the agent if no cache hit
    """
    chat = session.get(Chat, chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    fmt = request.format.lower()

    # Try cache: find the latest record with this question that has result_data
    statement = (
        select(ChatRecord)
        .where(ChatRecord.chat_id == chat_id)
        .where(ChatRecord.question == request.question)
        .where(ChatRecord.status == "completed")
        .order_by(ChatRecord.created_at.desc())
    )
    cached_record = session.exec(statement).first()

    if cached_record and cached_record.result_data:
        cached_data = cached_record.get_result_data()
        if cached_data and cached_data.get("data"):
            logger.info(f"Export cache hit: chat_id={chat_id}, record_id={cached_record.id}")
            return DataExtractionResponse(
                success=True,
                sql=cached_record.sql,
                data={"format": fmt, "data": cached_data.get("data", []),
                      "columns": cached_data.get("columns", []),
                      "row_count": cached_data.get("row_count", 0)},
                format=fmt,
            )

    # Cache miss: run agent
    logger.info(f"Export cache miss: chat_id={chat_id}, running agent")
    agent = get_agent()
    dfmt = DataFormat.JSON if fmt == "json" else DataFormat.MARKDOWN if fmt == "markdown" else DataFormat.CSV if fmt == "csv" else DataFormat.DICT
    result = await agent.run(
        chat.datasource_id,
        request.question,
        output_mode=OutputMode.DATA,
        data_format=dfmt,
    )
    return DataExtractionResponse(
        success=result.get("success", False),
        sql=result.get("last_sql"),
        data=result.get("export_data"),
        format=fmt,
    )

@router.get("/extract/{chat_id}/download")
async def download_data(
    chat_id: int,
    question: str,
    format: str = "csv",
    session: Session = Depends(get_session)
):
    """
    Download data as file - uses cached results when available.
    """
    import urllib.parse

    chat = session.get(Chat, chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    # Try cache first
    statement = (
        select(ChatRecord)
        .where(ChatRecord.chat_id == chat_id)
        .where(ChatRecord.question == question)
        .where(ChatRecord.status == "completed")
        .order_by(ChatRecord.created_at.desc())
    )
    cached_record = session.exec(statement).first()

    export_data = None
    if cached_record and cached_record.result_data:
        cached_data = cached_record.get_result_data()
        if cached_data and cached_data.get("data"):
            logger.info(f"Download cache hit: chat_id={chat_id}, record_id={cached_record.id}")
            data = cached_data.get("data", [])
            columns = cached_data.get("columns", [])
            if format.lower() == "csv":
                from backend.utils.csv_export import CSVExportConfig, CSVEncoding, CSVGenerator
                csv_config = CSVExportConfig(encoding=CSVEncoding.UTF8_BOM)
                generator = CSVGenerator(csv_config)
                content = generator.generate_full(data, columns)
                export_data = {"format": "csv", "content": content}
            else:
                export_data = {"format": "json", "data": data, "columns": columns}

    # Cache miss: run agent
    if export_data is None:
        logger.info(f"Download cache miss: chat_id={chat_id}, running agent")
        agent = get_agent()
        result = await agent.run(
            chat.datasource_id,
            question,
            output_mode=OutputMode.DATA,
            data_format=DataFormat.CSV if format.lower() == "csv" else DataFormat.JSON,
        )
        export_data = result.get("export_data") or {}

    # Build response
    title = chat.title or "export"
    ascii_title = "".join(c for c in title if c.isascii() and (c.isalnum() or c in (' ', '-', '_'))).strip()[:30] or "export"

    if format.lower() == "csv":
        content = export_data.get("content", "")
        filename = f"{ascii_title}.csv"
        cd = f'attachment; filename="{filename}"; filename*=UTF-8\'\'{urllib.parse.quote(title + ".csv")}'
        return StreamingResponse(
            iter([content.encode("utf-8")]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": cd},
        )

    return StreamingResponse(
        iter([json.dumps(export_data, ensure_ascii=False, default=str).encode("utf-8")]),
        media_type="application/json",
    )

@router.get("/message/{chat_id}/stream")
async def stream_message(
    chat_id: int,
    question: str,
    session: Session = Depends(get_session)
) -> StreamingResponse:
    """
    流式获取消息响应

    Args:
        chat_id: 对话ID
        question: 问题
        session: 数据库会话

    Returns:
        流式响应
    """
    # 检查对话
    chat = session.get(Chat, chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    # 创建对话记录
    record = ChatRecord(
        chat_id=chat_id,
        question=question,
        status="processing"
    )
    session.add(record)
    session.commit()
    session.refresh(record)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            agent = get_agent()
            start_time = datetime.now()

            # 流式执行Agent
            for event in agent.stream(chat.datasource_id, question):
                # 将事件转换为SSE格式
                event_data = json.dumps(event, ensure_ascii=False, default=str)
                yield f"data: {event_data}\n\n"

            # 处理完成
            duration = (datetime.now() - start_time).total_seconds() * 1000

            # 更新记录
            record.status = "completed"
            record.completed_at = datetime.now()
            record.duration_ms = int(duration)
            session.add(record)
            session.commit()

            # 发送完成事件
            yield f"data: {json.dumps({'step': 'done', 'status': 'completed'})}\n\n"

        except Exception as e:
            logger.error(f"Stream error: {e}")
            record.status = "error"
            record.error_message = str(e)
            record.completed_at = datetime.now()
            session.add(record)
            session.commit()

            yield f"data: {json.dumps({'step': 'error', 'error': str(e)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/{chat_id}/history")
async def get_chat_history(
    chat_id: int,
    session: Session = Depends(get_session)
) -> ChatHistory:
    """
    获取对话历史

    Args:
        chat_id: 对话ID
        session: 数据库会话

    Returns:
        对话历史
    """
    chat = session.get(Chat, chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    # 获取所有消息记录
    statement = select(ChatRecord).where(ChatRecord.chat_id == chat_id)
    records = session.exec(statement).all()

    messages = []
    for record in records:
        messages.append({
            "role": "user",
            "content": record.question,
            "timestamp": record.created_at
        })
        if record.result_summary:
            messages.append({
                "role": "assistant",
                "content": record.result_summary,
                "timestamp": record.completed_at
            })

    return ChatHistory(
        chat_id=chat_id,
        title=chat.title,
        messages=messages,
        datasource_id=chat.datasource_id,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
    )


@router.get("/")
async def list_chats(session: Session = Depends(get_session)) -> list:
    """
    列出所有对话

    Args:
        session: 数据库会话

    Returns:
        对话列表
    """
    statement = select(Chat).order_by(Chat.updated_at.desc())
    chats = session.exec(statement).all()

    return [
        {
            "id": chat.id,
            "title": chat.title,
            "datasource_id": chat.datasource_id,
            "created_at": chat.created_at.isoformat(),
            "updated_at": chat.updated_at.isoformat(),
        }
        for chat in chats
    ]

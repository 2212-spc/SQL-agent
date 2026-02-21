# LangGraph SQLBot

SQL-focused data analysis agent built on LangGraph and DuckDB. Provides a FastAPI backend for CSV-driven analysis and a pluggable data source interface for SQL backends.

## Features
- Natural language to SQL with validation and retries
- DuckDB-based execution for local CSV workflows
- Modular datasource adapters (CSV + SQL backends)
- Export helpers for CSV/JSON

## Supported Data Sources
- CSV upload via API
- SQL datasources via adapter configuration (SQLite/MySQL/PostgreSQL supported by adapter logic)

## Quickstart
### 1) Install
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 2) Configure
```bash
copy .env.example .env
```
Edit `.env` and set at least:
```env
OPENAI_API_KEY=sk-your-key
DATABASE_URL=sqlite:///./sqlbot.db
```

### 3) Initialize DB
```bash
python -c "from backend.core.database import init_db; init_db()"
```

### 4) Run
```bash
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

## API Overview
- `POST /api/upload/csv` upload CSV and create datasource
- `POST /api/chat/start` create a chat session
- `POST /api/chat/message/{chat_id}` run a question
- `GET /api/chat/message/{chat_id}/stream` stream responses (SSE)
- `POST /api/export/*` export query results

## Optional API Key
If `SQLBOT_API_KEY` is set in `.env`, all API calls must include:
```
X-SQLBOT-KEY: <SQLBOT_API_KEY>
```

## Project Structure (high level)
```
backend/
  adapters/     datasource adapters
  agents/       LangGraph agent and pipeline
  api/          FastAPI routes
  core/         config and DB
  modules/      RAG and utilities
```

#!/usr/bin/env python
"""
LangGraph SQLBot 命令行交互工具

使用方式:
    python chat.py
    python chat.py --file data.csv  # 直接加载文件

支持的命令:
    - 直接输入问题进行查询（支持多轮上下文，如「按地区分解呢」）
    - 上传 <文件名>  - 上传CSV/Excel（可多次加载多数据源）
    - 连接 <数据库>  - 连接数据库（可多次，多数据源）
    - 列表 / list    - 查看已加载的所有数据源
    - 切换 <id>      - 切换当前数据源
    - 导出 / export  - 导出为 CSV
    - 表格 / table   - 以表格形式显示结果
    - 历史 / history - 查看SQL历史
    - 清空 / clear   - 清空屏幕
    - 帮助 / help    - 显示帮助
    - 退出 / exit    - 退出程序
    跨数据源: 问「跨数据源」「联合查询」等且已加载≥2个数据源时自动启用
"""
import os
import sys
import argparse
import asyncio
from pathlib import Path
from datetime import datetime

# 确保项目根目录在路径中
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# 禁用ChromaDB遥测（消除烦人的警告）
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"] = "False"

# 加载环境变量
from dotenv import load_dotenv
load_dotenv(project_root / ".env")

# 设置日志级别，减少调试输出
import logging
logging.getLogger("backend").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.ERROR)
logging.getLogger("chromadb").setLevel(logging.ERROR)


def print_banner():
    """打印启动横幅"""
    print()
    print("╔════════════════════════════════════════════════════════════╗")
    print("║           🚀 LangGraph SQLBot 智能助手                     ║")
    print("║                                                            ║")
    print("║  💬 可以直接和我聊天，问任何问题                           ║")
    print("║  📊 上传数据后，可以用自然语言查询分析                     ║")
    print("║  ❓ 输入 '帮助' 查看所有命令                               ║")
    print("╚════════════════════════════════════════════════════════════╝")
    print()


def precompute_schema_embeddings(datasource_id: int, datasource, tables: list) -> dict:
    """
    预计算 Schema Embedding (P0 优化)
    
    在数据源连接时调用，加速后续检索
    """
    from backend.modules.rag.schema_embedding import schema_embedding_service
    from backend.modules.rag.hybrid_retriever import hybrid_retriever
    from backend.modules.rag.bm25_retriever import bm25_retriever
    
    try:
        print("   ⚡ 正在预计算 Schema 索引...")
        
        # 构建表信息
        table_infos = []
        for table in tables:
            try:
                schema = datasource.get_table_schema(table.name)
                table_info = {
                    "table_name": table.name,
                    "comment": getattr(table, 'comment', '') or '',
                    "columns": [
                        {
                            "name": col.name,
                            "type": str(col.data_type),
                            "comment": col.description or '',
                        }
                        for col in (schema.columns if schema else [])
                    ]
                }
                table_infos.append(table_info)
            except Exception as e:
                logging.debug(f"Skip table {table.name}: {e}")
        
        # 预计算 Embedding (P0 核心优化)
        stats = schema_embedding_service.precompute_embeddings(datasource_id, table_infos)
        
        # 同时索引到 BM25、混合检索器、Value Linking（ES 式列值检索）
        bm25_retriever.index_tables(datasource_id, table_infos)
        hybrid_retriever.index_tables(datasource_id, table_infos)
        try:
            from backend.modules.rag.value_retriever import value_retriever
            value_retriever.index_tables(datasource_id, table_infos)
        except Exception as e:
            logging.debug(f"Value retriever index skip: {e}")
        try:
            from backend.modules.rag.value_linking import value_linking_service
            table_names = [t.get("table_name") or getattr(t, "name", "") for t in table_infos]
            value_linking_service.index_cells_from_datasource(datasource_id, datasource, table_names=table_names or None)
        except Exception as e:
            logging.debug(f"Value linking index skip: {e}")

        print(f"   ✅ 索引完成: {stats.get('total', 0)} 表, {stats.get('elapsed_seconds', 0):.2f}秒")
        
        return stats
        
    except Exception as e:
        logging.warning(f"Precompute embeddings failed: {e}")
        return {"error": str(e)}


def print_help():
    """打印帮助信息"""
    help_text = """
╭─────────────────── 命令帮助 ───────────────────╮
│                                                 │
│  💬 对话模式                                    │
│     直接聊天       和我闲聊，问任何问题         │
│     数据查询       连接数据后，问数据相关问题   │
│                                                 │
│  📂 数据管理                                    │
│     上传 <文件>    上传CSV/Excel（可多次，多数据源） │
│     连接 <数据库>  连接数据库（可多次，多数据源）   │
│     列表 / list    查看已加载的所有数据源         │
│     切换 <id>      切换当前数据源为指定 ID        │
│     信息 / info    查看当前数据源信息           │
│                                                 │
│  🗄️ 数据库连接示例                              │
│     连接 postgresql host:5432 mydb user pass    │
│     连接 mysql host:3306 mydb user pass         │
│     连接 sqlite /path/to/db.sqlite              │
│     连接 clickhouse host:8123 mydb user pass    │
│                                                 │
│  📊 结果操作                                    │
│     导出 / export  导出结果为CSV                │
│     表格 / table   以表格形式显示结果           │
│                                                 │
│  📜 其他命令                                    │
│     历史 / history 查看SQL执行历史              │
│     清空 / clear   清空屏幕                     │
│     帮助 / help    显示此帮助                   │
│     退出 / exit    退出程序                     │
│                                                 │
╰─────────────────────────────────────────────────╯
"""
    print(help_text)


def format_table(data: list, columns: list, max_rows: int = 20) -> str:
    """格式化数据为表格字符串"""
    if not data:
        return "  (无数据)"
    
    # 限制行数
    show_data = data[:max_rows]
    truncated = len(data) > max_rows
    
    # 计算每列宽度
    col_widths = {}
    for col in columns:
        col_widths[col] = max(
            len(str(col)),
            max(len(str(row.get(col, ""))) for row in show_data) if show_data else 0
        )
        col_widths[col] = min(col_widths[col], 30)  # 限制最大宽度
    
    # 构建表格
    lines = []
    
    # 表头
    header = "│ " + " │ ".join(
        str(col).ljust(col_widths[col])[:col_widths[col]] 
        for col in columns
    ) + " │"
    separator = "├─" + "─┼─".join("─" * col_widths[col] for col in columns) + "─┤"
    top_border = "┌─" + "─┬─".join("─" * col_widths[col] for col in columns) + "─┐"
    bottom_border = "└─" + "─┴─".join("─" * col_widths[col] for col in columns) + "─┘"
    
    lines.append(top_border)
    lines.append(header)
    lines.append(separator)
    
    # 数据行
    for row in show_data:
        row_str = "│ " + " │ ".join(
            str(row.get(col, "")).ljust(col_widths[col])[:col_widths[col]]
            for col in columns
        ) + " │"
        lines.append(row_str)
    
    lines.append(bottom_border)
    
    if truncated:
        lines.append(f"  ... 还有 {len(data) - max_rows} 行未显示")
    
    return "\n".join(lines)


# 跨数据源意图关键词（与 pipeline/routing 一致）
_CROSS_SOURCE_KEYWORDS = [
    "跨数据源", "跨库", "跨源", "联合查询", "合并数据源",
    "多个数据源", "所有数据源", "不同数据源",
    "cross source", "cross database", "multiple datasources",
    "join different", "combine data",
]


class ChatSession:
    """聊天会话管理（支持多数据源 + 多轮上下文）"""
    
    def __init__(self):
        self.datasource_id = None  # 当前主数据源 ID（单源查询或跨源时的主源）
        self.datasource_info = None  # 当前数据源详情（兼容单源展示）
        self.datasources = {}  # 所有已加载数据源: id -> info dict
        self._next_ds_id = 1  # 下一个分配的数据源 ID
        self.last_result = None
        self.last_sql = None
        self.sql_history = []
        self.agent = None
        self.llm = None
        self.chat_history = []  # 普通聊天历史
        self.clarification_agent = None  # 追问Agent
        self.pending_clarification = None  # 待处理的追问状态
        
    async def initialize(self):
        """初始化Agent和LLM"""
        print("⏳ 正在初始化...")
        
        from backend.agents.sqlbot_agent import SQLBotAgent
        from backend.core.llm_factory import LLMFactory
        from backend.core.config import settings
        from backend.modules.rag.few_shot import init_standard_examples

        # 初始化 SQL Agent
        self.agent = SQLBotAgent(verbose=False)

        # 初始化普通聊天 LLM
        self.llm = LLMFactory.from_settings()

        # 追问Agent（仅当 USE_CLARIFICATION=True 时启用）
        if getattr(settings, "USE_CLARIFICATION", False):
            from backend.agents.clarification_agent import ClarificationAgent
            self.clarification_agent = ClarificationAgent(use_llm=False)
        
        # P2 优化：初始化标准 Few-shot 示例
        try:
            init_standard_examples()
        except Exception as e:
            logging.debug(f"Init few-shot examples: {e}")
        
        print("✅ 初始化完成")
        print()
    
    async def chat(self, message: str) -> str:
        """普通聊天（非数据查询）"""
        from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
        
        # 系统提示（与帮助/实际能力一致，避免 LLM 回答“只支持 CSV”等错误信息）
        system_prompt = """你是数据分析助手 SQLBot。请按以下能力回答用户，不要编造或缩小能力范围。

## 支持的数据源
1. **文件**：CSV、Excel（.xlsx/.xls），命令「上传 <文件名>」
2. **数据库**：支持直接连接，命令「连接 <类型> <参数>」
   - PostgreSQL、MySQL、SQLite、ClickHouse、Oracle、SQL Server 等
   - 示例：连接 postgresql localhost:5432 mydb user pass
   - 示例：连接 mysql host:3306 dbname root 123456
   - 示例：连接 sqlite /path/to/db.sqlite
3. **多数据源**：可多次上传或连接，用「列表」查看所有数据源，「切换 <id>」切换当前；问「跨数据源」「联合查询」时可同时查多个数据源

## 你能做的事
- 用自然语言提问，自动生成 SQL 并返回结果
- 多轮续问（如先问「2024年销售额」再问「按地区分解呢」）
- 导出结果为 CSV、表格展示、查看 SQL 历史等

当前状态：{datasource_status}
若用户想查数据但尚未加载，请提醒：可「上传 <文件>」或「连接 <数据库类型> <参数>」（输入「帮助」看示例）。

请用中文简洁友好地回答，且务必根据上述真实能力回答，不要说“只支持 CSV”或“不支持数据库”。"""
        
        if not self.datasources:
            datasource_status = "未加载数据"
        elif len(self.datasources) == 1 and self.datasource_info:
            if "file" in self.datasource_info:
                datasource_status = f"已加载 {self.datasource_info['file']}（{self.datasource_info.get('rows', '?')}行）"
            else:
                datasource_status = f"已连接 {self.datasource_info.get('database', '数据库')}（{self.datasource_info.get('table_count', 0)} 表）"
        else:
            datasource_status = f"已加载 {len(self.datasources)} 个数据源（当前 ID: {self.datasource_id}）"
        
        messages = [
            SystemMessage(content=system_prompt.format(datasource_status=datasource_status))
        ]
        
        # 添加历史对话（最近5轮）
        for h in self.chat_history[-10:]:
            messages.append(h)
        
        # 添加当前消息
        messages.append(HumanMessage(content=message))
        
        try:
            response = await self.llm.ainvoke(messages)
            reply = response.content
            
            # 记录历史
            self.chat_history.append(HumanMessage(content=message))
            self.chat_history.append(AIMessage(content=reply))
            
            return reply
        except Exception as e:
            return f"抱歉，我遇到了一些问题：{e}"
    
    def is_data_query(self, message: str) -> bool:
        """判断是否是数据查询请求"""
        # 数据查询关键词（扩展版）
        query_keywords = [
            # 原有关键词
            "统计", "查询", "计算", "分析", "多少", "哪些", "列出", "显示",
            "找出", "筛选", "排序", "分组", "汇总", "平均", "最大", "最小",
            "总计", "合计", "数量", "金额", "占比", "比例", "趋势",
            "select", "count", "sum", "avg", "group", "where", "order",
            "top", "前", "后", "最高", "最低", "超过", "低于", "大于", "小于",
            # 新增：对比/比较类
            "对比", "比较", "差异", "差距", "vs", "versus",
            # 新增：查看类
            "看下", "看看", "查看", "了解", "展示", "情况", "怎样", "如何",
            # 新增：聚合类
            "各个", "每个", "所有", "全部", "分别", "各自",
            # 新增：趋势/变化类
            "增长", "下降", "变化", "排名", "排序", "top", "前几",
            # 新增：常见数据字段名（中文）
            "城市", "产品", "门店", "订单", "销售", "收入", "销量",
            "品类", "类别", "渠道", "来源", "日期", "时间", "月份",
            # 新增：店铺类型
            "旗舰店", "加盟店", "专柜", "店铺",
        ]
        
        msg_lower = message.lower()
        
        # 如果有数据源且包含查询关键词
        if self.datasource_id:
            for keyword in query_keywords:
                if keyword in msg_lower:
                    return True
        
        return False
    
    async def upload_file(self, filepath: str) -> bool:
        """上传文件（支持 CSV 和 Excel）"""
        from backend.adapters.csv_datasource import CSVDataSource
        from backend.adapters.excel_datasource import ExcelDataSource
        from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
        from backend.agents.tools import set_datasource_handler
        
        path = Path(filepath)
        if not path.exists():
            print(f"❌ 文件不存在: {filepath}")
            return False
        
        # 判断文件类型
        suffix = path.suffix.lower()
        if suffix == '.csv':
            ds_type = DataSourceType.CSV
            ds_class = CSVDataSource
        elif suffix in ['.xlsx', '.xls']:
            ds_type = DataSourceType.EXCEL
            ds_class = ExcelDataSource
        else:
            print(f"❌ 不支持的文件类型: {suffix}")
            print("   支持: .csv, .xlsx, .xls")
            return False
        
        print(f"⏳ 正在加载文件: {path.name}...")
        
        try:
            # 分配唯一 ID（支持多数据源）
            self.datasource_id = self._next_ds_id
            self._next_ds_id += 1
            
            # 创建DataSource元数据
            ds_metadata = DataSourceMetadata(
                id=str(self.datasource_id),
                name=path.stem,
                type=ds_type,
                connection_config={
                    "file_path": str(path.absolute()),
                    "has_header": True,
                    "auto_detect": True,
                }
            )
            
            # 创建数据源
            datasource = ds_class(ds_metadata)
            datasource.connect()
            
            # 注册数据源
            set_datasource_handler(self.datasource_id, datasource)
            
            # 获取信息
            tables = datasource.get_tables()
            if tables:
                table = tables[0]
                schema = datasource.get_table_schema(table.name)
                info = {
                    "file": path.name,
                    "type": ds_type.display_name,
                    "table": table.name,
                    "rows": table.row_count,
                    "columns": [col.name for col in schema.columns] if schema else [],
                    "tables": [t.name for t in tables] if len(tables) > 1 else None,
                }
                self.datasource_info = info
                self.datasources[self.datasource_id] = info
            
            print(f"✅ 文件加载成功!")
            print(f"   📄 文件: {path.name} ({ds_type.display_name})")
            print(f"   📊 数据: {self.datasource_info['rows']} 行, {len(self.datasource_info['columns'])} 列")
            print(f"   🔢 数据源ID: {self.datasource_id}")
            
            # 如果有多个工作表（Excel）
            if self.datasource_info.get('tables') and len(self.datasource_info['tables']) > 1:
                print(f"   📑 工作表: {', '.join(self.datasource_info['tables'])}")
            
            # P0 优化：预计算 Schema Embedding
            precompute_schema_embeddings(self.datasource_id, datasource, tables)
            print()
            
            # 显示列信息
            cols = self.datasource_info['columns']
            if len(cols) <= 10:
                print(f"   📋 列: {', '.join(cols)}")
            else:
                print(f"   📋 列: {', '.join(cols[:10])}... (共{len(cols)}列)")
            print()
            
            return True
            
        except Exception as e:
            print(f"❌ 加载失败: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    async def connect_database(self, db_type: str, connection_str: str) -> bool:
        """
        连接数据库
        
        Args:
            db_type: 数据库类型 (postgresql, mysql, sqlite, clickhouse, oracle, sqlserver)
            connection_str: 连接字符串，格式：
                - SQL数据库: host:port database username password
                - SQLite: /path/to/database.sqlite
        
        Returns:
            bool: 是否连接成功
        """
        from backend.core.datasource_factory import DataSourceRegistry
        from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
        from backend.agents.tools import set_datasource_handler
        
        # 支持的数据库类型
        supported_types = ['postgresql', 'mysql', 'sqlite', 'clickhouse', 'oracle', 'sqlserver']
        
        if db_type.lower() not in supported_types:
            print(f"❌ 不支持的数据库类型: {db_type}")
            print(f"   支持: {', '.join(supported_types)}")
            return False
        
        try:
            ds_type = DataSourceType.from_code(db_type.lower())
        except ValueError:
            print(f"❌ 无效的数据库类型: {db_type}")
            return False
        
        print(f"⏳ 正在连接 {ds_type.display_name}...")
        
        try:
            # 解析连接字符串
            if db_type.lower() == 'sqlite':
                # SQLite: 路径
                db_path = connection_str.strip()
                connection_config = {
                    "database_path": db_path,
                }
                db_name = Path(db_path).stem
            else:
                # 其他数据库: host:port database username password
                parts = connection_str.split()
                if len(parts) < 4:
                    print(f"❌ 连接参数不完整")
                    print(f"   格式: 连接 {db_type} host:port database username password")
                    return False
                
                host_port = parts[0]
                database = parts[1]
                username = parts[2]
                password = parts[3] if len(parts) > 3 else ""
                
                # 解析 host:port
                if ':' in host_port:
                    host, port = host_port.rsplit(':', 1)
                    port = int(port)
                else:
                    host = host_port
                    # 默认端口
                    default_ports = {
                        'postgresql': 5432,
                        'mysql': 3306,
                        'clickhouse': 8123,
                        'oracle': 1521,
                        'sqlserver': 1433,
                    }
                    port = default_ports.get(db_type.lower(), 5432)
                
                connection_config = {
                    "host": host,
                    "port": port,
                    "database": database,
                    "username": username,
                    "password": password,
                }
                db_name = database
            
            # 分配唯一 ID（支持多数据源）
            self.datasource_id = self._next_ds_id
            self._next_ds_id += 1
            
            # 创建元数据
            ds_metadata = DataSourceMetadata(
                id=str(self.datasource_id),
                name=f"{db_type}_{db_name}",
                type=ds_type,
                connection_config=connection_config,
            )
            
            # 创建并连接数据源
            datasource = DataSourceRegistry.create_datasource(ds_metadata, auto_connect=True)
            
            # 注册数据源
            set_datasource_handler(self.datasource_id, datasource)
            
            # 获取信息
            tables = datasource.get_tables()
            table_names = [t.name for t in tables]
            
            # 获取第一个表的结构作为示例
            columns = []
            if tables:
                schema = datasource.get_table_schema(tables[0].name)
                columns = [col.name for col in schema.columns] if schema else []
            
            info = {
                "type": ds_type.display_name,
                "database": db_name,
                "host": connection_config.get("host", "local"),
                "tables": table_names,
                "table_count": len(tables),
                "columns": columns,
            }
            self.datasource_info = info
            self.datasources[self.datasource_id] = info
            
            print(f"✅ 数据库连接成功!")
            print(f"   🗄️ 类型: {ds_type.display_name}")
            print(f"   📍 地址: {connection_config.get('host', 'local')}:{connection_config.get('port', '')}")
            print(f"   📚 数据库: {db_name}")
            print(f"   📊 表数量: {len(tables)}")
            print(f"   🔢 数据源ID: {self.datasource_id}")
            
            # P0 优化：预计算 Schema Embedding
            precompute_schema_embeddings(self.datasource_id, datasource, tables)
            print()
            
            # 显示表信息
            if len(table_names) <= 10:
                print(f"   📋 表: {', '.join(table_names)}")
            else:
                print(f"   📋 表: {', '.join(table_names[:10])}... (共{len(table_names)}个)")
            print()
            
            return True
            
        except Exception as e:
            print(f"❌ 连接失败: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def check_clarification(self, question: str) -> bool:
        """
        检查问题是否需要澄清
        
        Returns:
            bool: 如果需要澄清返回True，否则返回False
        """
        if not self.clarification_agent:
            return False
        
        try:
            result = self.clarification_agent.check_ambiguity(question)
            
            if result.need_clarification and result.clarification_question:
                # 保存待处理的澄清状态
                self.pending_clarification = {
                    "original_question": question,
                    "clarification": result,
                }
                
                # 显示追问
                cq = result.clarification_question
                print(f"❓ {cq.question}")
                print()
                if cq.options:
                    for i, opt in enumerate(cq.options, 1):
                        print(f"   {i}. {opt}")
                    print()
                    print("💡 请输入选项编号或直接描述您的需求：")
                
                return True
            
        except Exception as e:
            # 澄清检测出错时不阻塞查询
            pass
        
        return False
    
    def handle_clarification_response(self, response: str) -> str:
        """
        处理用户对追问的回答，整合成完整问题
        
        Args:
            response: 用户的回答（可能是选项编号或自定义输入）
            
        Returns:
            str: 整合后的完整问题
        """
        if not self.pending_clarification:
            return response
        
        original_question = self.pending_clarification["original_question"]
        clarification = self.pending_clarification["clarification"]
        cq = clarification.clarification_question
        
        # 尝试解析选项编号
        user_answer = response.strip()
        if user_answer.isdigit():
            idx = int(user_answer) - 1
            if 0 <= idx < len(cq.options):
                user_answer = cq.options[idx]
        
        # 使用ClarificationAgent整合答案
        try:
            refined = self.clarification_agent.integrate_answer(
                original_question=original_question,
                clarification=cq,
                user_answer=user_answer
            )
            # 清除待处理状态
            self.pending_clarification = None
            return refined
        except Exception:
            # 整合失败时直接拼接
            self.pending_clarification = None
            return f"{original_question}，{user_answer}"
    
    def _is_cross_source_intent(self, message: str) -> bool:
        """是否跨数据源查询意图"""
        q = message.lower()
        return any(kw in q for kw in _CROSS_SOURCE_KEYWORDS)

    async def query(self, question: str) -> dict:
        """执行查询（支持多轮上下文 + 跨数据源）"""
        if not self.datasources:
            print("❌ 请先上传数据文件或连接数据库 (输入: 上传 <文件名> 或 连接 <类型> <参数>)")
            return None
        
        # 检查是否需要澄清（仅对原始问题检测，已澄清的问题跳过）
        if not self.pending_clarification and self.check_clarification(question):
            # 需要澄清，等待用户回答
            return {"needs_clarification": True}
        
        # 多轮上下文：上一轮问题与 SQL
        conversation_context = None
        if self.sql_history:
            last = self.sql_history[-1]
            conversation_context = {
                "previous_question": last.get("question", ""),
                "previous_sql": last.get("sql", ""),
            }
        
        # 跨数据源：多个数据源且用户表达跨源意图时传入全部 id
        selected_datasource_ids = None
        if len(self.datasources) >= 2 and self._is_cross_source_intent(question):
            selected_datasource_ids = list(self.datasources.keys())
            print(f"🔗 跨数据源模式: 使用 {len(selected_datasource_ids)} 个数据源 (ID: {selected_datasource_ids})")
        
        print(f"🔍 正在查询...")
        print()
        
        try:
            from backend.agents.sqlbot_agent import OutputMode, DataFormat
            
            result = await self.agent.run(
                datasource_id=self.datasource_id,
                question=question,
                output_mode=OutputMode.DATA,
                data_format=DataFormat.JSON,
                conversation_context=conversation_context,
                selected_datasource_ids=selected_datasource_ids,
            )
            
            if result.get("success"):
                export_data = result.get("export_data", {})
                data = export_data.get("data", [])
                columns = export_data.get("columns", [])
                row_count = export_data.get("row_count", 0)
                
                self.last_result = {"data": data, "columns": columns}
                self.last_sql = result.get("last_sql")
                
                # 记录历史
                if self.last_sql:
                    self.sql_history.append({
                        "time": datetime.now().strftime("%H:%M:%S"),
                        "question": question,
                        "sql": self.last_sql,
                        "rows": row_count
                    })
                
                print(f"📊 查询结果 ({row_count} 行):")
                print()
                
                if data and columns:
                    print(format_table(data, columns))
                else:
                    print("  (无数据)")
                
                print()
                
                # 显示生成的SQL
                if self.last_sql:
                    print(f"💡 SQL: {self.last_sql[:100]}{'...' if len(self.last_sql) > 100 else ''}")
                    print()
                
                return result
            else:
                error = result.get("error", "未知错误")
                print(f"❌ 查询失败: {error}")
                print()
                return None
                
        except Exception as e:
            print(f"❌ 查询出错: {e}")
            print()
            return None
    
    def export_csv(self, filename: str = None) -> bool:
        """导出为CSV"""
        if not self.last_result or not self.last_result.get("data"):
            print("❌ 没有可导出的数据，请先执行查询")
            return False
        
        import csv
        
        # 默认文件名
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"output/query_{timestamp}.csv"
        
        # 确保目录存在
        output_dir = Path(filename).parent
        output_dir.mkdir(parents=True, exist_ok=True)
        
        try:
            data = self.last_result["data"]
            columns = self.last_result["columns"]
            
            with open(filename, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.DictWriter(f, fieldnames=columns)
                writer.writeheader()
                writer.writerows(data)
            
            print(f"✅ 已导出到: {filename}")
            print(f"   📊 共 {len(data)} 行数据")
            print()
            return True
            
        except Exception as e:
            print(f"❌ 导出失败: {e}")
            return False
    
    def show_datasource_list(self):
        """显示所有已加载数据源列表"""
        if not self.datasources:
            print("❌ 未加载任何数据源，请先上传文件或连接数据库")
            return
        print()
        print("╭─────────────── 数据源列表 ───────────────╮")
        for ds_id, info in self.datasources.items():
            current = " (当前)" if ds_id == self.datasource_id else ""
            if "file" in info:
                print(f"│  ID {ds_id}{current}: {info['file']} ({info.get('rows', '?')} 行)")
            else:
                print(f"│  ID {ds_id}{current}: {info.get('database', '?')} @ {info.get('host', '?')} ({info.get('table_count', 0)} 表)")
        print("╰──────────────────────────────────────────╯")
        print("  使用「切换 <id>」可切换当前数据源；问「跨数据源/联合查询」可同时查多源")
        print()

    def switch_datasource(self, ds_id: int) -> bool:
        """切换当前数据源"""
        if ds_id not in self.datasources:
            print(f"❌ 数据源 ID {ds_id} 不存在，使用「列表」查看已加载的数据源")
            return False
        self.datasource_id = ds_id
        self.datasource_info = self.datasources[ds_id]
        print(f"✅ 已切换当前数据源为 ID {ds_id}")
        print()
        return True

    def show_info(self):
        """显示当前数据源信息"""
        if not self.datasource_info and not self.datasources:
            print("❌ 未加载数据源，请先上传文件或连接数据库")
            return
        if not self.datasource_info and self.datasources:
            self.datasource_info = self.datasources.get(self.datasource_id)
        if not self.datasource_info:
            print("❌ 当前数据源无效，使用「列表」查看并「切换 <id>」")
            return
        
        print()
        print("╭─────────────── 数据源信息 ───────────────╮")
        
        # 判断是文件还是数据库
        if 'file' in self.datasource_info:
            # 文件数据源
            print(f"│  📄 文件: {self.datasource_info['file']}")
            ds_type = self.datasource_info.get('type', 'CSV File')
            print(f"│  📁 类型: {ds_type}")
            print(f"│  📊 数据: {self.datasource_info.get('rows', 'N/A')} 行")
        else:
            # 数据库数据源
            print(f"│  🗄️ 类型: {self.datasource_info.get('type', 'Database')}")
            print(f"│  📍 地址: {self.datasource_info.get('host', 'N/A')}")
            print(f"│  📚 数据库: {self.datasource_info.get('database', 'N/A')}")
            print(f"│  📊 表数量: {self.datasource_info.get('table_count', 0)}")
        
        print(f"│  🔢 数据源ID: {self.datasource_id}")
        print("│")
        
        # 显示表/列信息
        if 'tables' in self.datasource_info and self.datasource_info['tables']:
            tables = self.datasource_info['tables']
            print("│  📋 表:")
            for t in tables[:10]:
                print(f"│     - {t}")
            if len(tables) > 10:
                print(f"│     ... (共 {len(tables)} 个)")
        elif 'columns' in self.datasource_info:
            print("│  📋 列名:")
            for col in self.datasource_info['columns'][:15]:
                print(f"│     - {col}")
            if len(self.datasource_info['columns']) > 15:
                print(f"│     ... (共 {len(self.datasource_info['columns'])} 列)")
        
        print("╰──────────────────────────────────────────╯")
        print()
    
    def show_history(self):
        """显示SQL历史"""
        if not self.sql_history:
            print("📜 暂无历史记录")
            return
        
        print()
        print("╭─────────────── SQL历史 ───────────────╮")
        for i, h in enumerate(self.sql_history[-10:], 1):
            print(f"│  [{h['time']}] {h['question'][:30]}...")
            print(f"│  → {h['sql'][:50]}... ({h['rows']}行)")
            print("│")
        print("╰────────────────────────────────────────╯")
        print()


async def main():
    parser = argparse.ArgumentParser(description="LangGraph SQLBot 交互工具")
    parser.add_argument("--file", "-f", help="启动时自动加载的文件")
    parser.add_argument("--verbose", "-v", action="store_true", help="显示详细调试日志")
    args = parser.parse_args()
    
    # 如果需要详细日志
    if args.verbose:
        logging.getLogger("backend").setLevel(logging.DEBUG)
        print("🔧 调试模式已开启")
        print()
    
    print_banner()
    
    session = ChatSession()
    await session.initialize()
    
    # 自动加载文件
    if args.file:
        await session.upload_file(args.file)
    
    # 主循环
    while True:
        try:
            user_input = input("📝 > ").strip()
            
            if not user_input:
                continue
            
            # 命令处理
            cmd = user_input.lower()
            
            # 退出
            if cmd in ["退出", "exit", "quit", "q"]:
                print("👋 再见!")
                break
            
            # 帮助
            elif cmd in ["帮助", "help", "h", "?"]:
                print_help()
            
            # 清空
            elif cmd in ["清空", "clear", "cls"]:
                os.system('cls' if os.name == 'nt' else 'clear')
                print_banner()
            
            # 上传文件
            elif cmd.startswith("上传 ") or cmd.startswith("upload "):
                filepath = user_input.split(" ", 1)[1].strip()
                await session.upload_file(filepath)
            
            # 连接数据库
            elif cmd.startswith("连接 ") or cmd.startswith("connect "):
                parts = user_input.split(" ", 2)
                if len(parts) < 3:
                    print("❌ 格式: 连接 <数据库类型> <连接参数>")
                    print("   示例: 连接 postgresql localhost:5432 mydb user pass")
                    print("   示例: 连接 mysql 192.168.1.1:3306 mydb root 123456")
                    print("   示例: 连接 sqlite /path/to/db.sqlite")
                else:
                    db_type = parts[1].strip()
                    connection_str = parts[2].strip()
                    await session.connect_database(db_type, connection_str)
            
            # 导出
            elif cmd in ["导出", "export"]:
                session.export_csv()
            elif cmd.startswith("导出 ") or cmd.startswith("export "):
                filename = user_input.split(" ", 1)[1].strip()
                session.export_csv(filename)
            
            # 数据源列表
            elif cmd in ["列表", "list", "数据源列表"]:
                session.show_datasource_list()
            # 切换数据源
            elif cmd.startswith("切换 ") or cmd.startswith("switch "):
                part = user_input.split(" ", 1)[1].strip()
                if part.isdigit():
                    session.switch_datasource(int(part))
                else:
                    print("❌ 格式: 切换 <数据源ID>，使用「列表」查看 ID")
            # 数据源信息
            elif cmd in ["信息", "info"]:
                session.show_info()
            
            # 表格显示
            elif cmd in ["表格", "table"]:
                if session.last_result and session.last_result.get("data"):
                    print(format_table(
                        session.last_result["data"],
                        session.last_result["columns"],
                        max_rows=50
                    ))
                else:
                    print("❌ 没有数据可显示")
            
            # SQL历史
            elif cmd in ["历史", "history"]:
                session.show_history()
            
            # 直接SQL
            elif cmd.startswith("sql "):
                sql = user_input[4:].strip()
                print(f"⚠️ 直接执行SQL暂未实现，请使用自然语言查询")
            
            # 智能判断：数据查询 or 普通聊天
            else:
                # 检查是否有待处理的澄清（用户回答追问）
                if session.pending_clarification:
                    # 用户回答了追问，整合问题后执行查询
                    refined_question = session.handle_clarification_response(user_input)
                    print(f"📝 理解为: {refined_question}")
                    print()
                    await session.query(refined_question)
                elif session.is_data_query(user_input):
                    # 数据查询
                    result = await session.query(user_input)
                    # 如果返回需要澄清，等待下一轮输入
                    if result and result.get("needs_clarification"):
                        pass  # 追问已显示，等待用户回答
                else:
                    # 普通聊天
                    print("💬 ", end="", flush=True)
                    reply = await session.chat(user_input)
                    print(reply)
                    print()
                
        except KeyboardInterrupt:
            print("\n👋 再见!")
            break
        except EOFError:
            print("\n👋 再见!")
            break
        except Exception as e:
            print(f"❌ 错误: {e}")


if __name__ == "__main__":
    asyncio.run(main())


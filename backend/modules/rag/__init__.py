"""
RAG模块 - 检索增强生成

包含：
- vector_store: 向量存储管理
- schema_embedding: Schema嵌入和向量检索（P0 预计算优化）
- bm25_retriever: BM25关键词检索
- hybrid_retriever: 混合检索（向量+BM25+热度）
- async_retriever: 异步并发检索
- terminology: 业务术语表（P1 术语系统）
- few_shot: Few-shot示例检索（P2 示例学习）
- column_ranker: LLM列级精排（P1 大表优化）
- value_linking: 取值召回 Value Linking（ES/本地 BM25，参考 JoyAgent）
"""

from .vector_store import vector_store_manager, VectorStoreManager
from .schema_embedding import schema_embedding_service, SchemaEmbeddingService
from .terminology import terminology_service, TerminologyService
from .few_shot import few_shot_service, FewShotService, init_standard_examples
from .bm25_retriever import bm25_retriever, BM25Retriever
from .hybrid_retriever import hybrid_retriever, HybridRetriever
from .column_ranker import column_ranking_service, ColumnRankingService, ColumnRanker
from .value_retriever import value_retriever, ValueRetriever
from .query_rewrite import query_rewrite_service, QueryRewriteService, RewriteResult
from .analysis_cot import analysis_cot_service, AnalysisCoTService, AnalysisCoTResult, AnalysisStep
try:
    from .value_linking import value_linking_service, ValueLinkingService
except ImportError:
    value_linking_service = None
    ValueLinkingService = None
from .async_retriever import (
    async_retriever,
    AsyncRetriever,
    batch_schema_retriever,
    BatchSchemaRetriever,
    RetrievalTask,
    RetrievalTaskResult,
)

__all__ = [
    # Vector Store
    'vector_store_manager',
    'VectorStoreManager',
    
    # Schema Embedding (P0: 预计算优化)
    'schema_embedding_service',
    'SchemaEmbeddingService',
    
    # Terminology (P1: 术语系统)
    'terminology_service',
    'TerminologyService',
    
    # Few-shot (P2: 示例学习)
    'few_shot_service',
    'FewShotService',
    'init_standard_examples',
    
    # Column Ranker (P1: 列级精排)
    'column_ranking_service',
    'ColumnRankingService',
    'ColumnRanker',
    
    # BM25 Retriever
    'bm25_retriever',
    'BM25Retriever',
    
    # Hybrid Retriever
    'hybrid_retriever',
    'HybridRetriever',
    # Value Linking (ES 式列值检索)
    'value_retriever',
    'ValueRetriever',
    # Query 改写 + Thinking 三阶段
    'query_rewrite_service',
    'QueryRewriteService',
    'RewriteResult',
    # CodeAgent 分析 CoT
    'analysis_cot_service',
    'AnalysisCoTService',
    'AnalysisCoTResult',
    'AnalysisStep',
    # Async Retriever
    'async_retriever',
    'AsyncRetriever',
    'batch_schema_retriever',
    'BatchSchemaRetriever',
    'RetrievalTask',
    'RetrievalTaskResult',
    'value_linking_service',
    'ValueLinkingService',
]

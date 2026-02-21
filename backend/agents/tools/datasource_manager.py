"""
数据源管理器 - 管理数据源缓存

参考JoyAgent的db模块设计
"""
from typing import Dict, Optional
import logging
import os

from backend.core.datasource_interface import DataSourceInterface

logger = logging.getLogger(__name__)

# 全局数据源缓存 (存储DataSourceInterface实例)
_datasource_cache: Dict[int, DataSourceInterface] = {}


def set_datasource_handler(datasource_id: int, handler: DataSourceInterface, *, bootstrap: bool = True):
    """设置数据源处理器缓存（使用新的DataSourceInterface）"""
    _datasource_cache[datasource_id] = handler
    logger.info(f"Registered datasource handler: id={datasource_id}")

    # Optional: bootstrap retrieval indexes on registration so RAG is effective immediately.
    auto_bootstrap = os.getenv("SQLBOT_AUTO_BOOTSTRAP", "1").strip().lower() not in {"0", "false", "no", "off"}
    if bootstrap and auto_bootstrap:
        try:
            from backend.modules.data_pipeline.bootstrap import bootstrap_datasource

            bootstrap_datasource(datasource_id, handler)
        except Exception as e:
            logger.warning(f"Datasource bootstrap skipped/failed for id={datasource_id}: {e}")


def get_datasource_handler(datasource_id: int) -> Optional[DataSourceInterface]:
    """获取数据源处理器"""
    return _datasource_cache.get(datasource_id)


def clear_datasource_cache():
    """清空数据源缓存"""
    for ds_id, ds in list(_datasource_cache.items()):
        try:
            ds.disconnect()
            logger.info(f"Disconnected datasource: id={ds_id}")
        except Exception as e:
            logger.warning(f"Error disconnecting datasource {ds_id}: {e}")
    _datasource_cache.clear()


def get_all_datasource_ids() -> list:
    """获取所有已注册的数据源ID"""
    return list(_datasource_cache.keys())


def has_datasource(datasource_id: int) -> bool:
    """检查数据源是否存在"""
    return datasource_id in _datasource_cache


# DataSource Manager singleton object for backward compatibility
class DataSourceManager:
    """数据源管理器单例对象"""

    def set_datasource_handler(self, datasource_id: int, handler: DataSourceInterface):
        """设置数据源处理器缓存"""
        return set_datasource_handler(datasource_id, handler)

    def get_datasource_handler(self, datasource_id: int) -> Optional[DataSourceInterface]:
        """获取数据源处理器"""
        return get_datasource_handler(datasource_id)

    def clear_datasource_cache(self):
        """清空数据源缓存"""
        return clear_datasource_cache()

    def get_all_datasource_ids(self) -> list:
        """获取所有已注册的数据源ID"""
        return get_all_datasource_ids()

    def has_datasource(self, datasource_id: int) -> bool:
        """检查数据源是否存在"""
        return has_datasource(datasource_id)


# Singleton instance
datasource_manager = DataSourceManager()










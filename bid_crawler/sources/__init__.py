"""数据源适配器包。统一返回 Notice 列表。"""

from . import multi_engine

# 全口径多引擎检索（360/必应/搜狗移动/百度移动）为唯一主力入口
SOURCES = [multi_engine]

__all__ = ["SOURCES", "multi_engine"]

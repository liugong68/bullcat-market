"""数据源适配器包。统一返回 Notice 列表。"""

from . import search

# 已启用的数据源：全网检索（360）为唯一主力入口
SOURCES = [search]

__all__ = ["SOURCES", "search"]

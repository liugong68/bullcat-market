"""数据源适配器包：全口径多引擎检索 + 官方平台/业主官网直连 + 聚合补漏回溯。"""

from . import multi_engine, portals

# SOURCES 保留给历史调用方；pipeline 显式分别调用 multi_engine 与 portals
SOURCES = [multi_engine, portals]

__all__ = ["SOURCES", "multi_engine", "portals"]

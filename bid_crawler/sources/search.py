"""兼容层：旧版全网检索入口已并入 sources/multi_engine.py。

历史原因：本文件曾直接调用 config.SOGOU_BASE（已在重构中移除），
保留本模块仅用于兼容外部 import，不再执行独立检索逻辑。
全口径检索统一由 multi_engine.fetch() 承担。
"""

from __future__ import annotations

from datetime import date

from ..models import Notice
from . import multi_engine

NAME = "全口径多引擎（兼容入口）"


def fetch(win_start: date, win_end: date, max_queries: int = 120) -> list[Notice]:
    return multi_engine.fetch(win_start, win_end, max_queries=max_queries)

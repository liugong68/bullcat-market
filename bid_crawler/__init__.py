"""bid_crawler：辽宁招标情报采集 + TokenHub 分析模块。

职责：
- 抓取辽宁省内官方公共资源交易平台的招标公告（现阶段主力：大连站）；
- 近 7 天过滤 + 基于历史简报的去重；
- 用 TokenHub 做结构化抽取与"文星适配度"分析；
- 生成深色科技风 HTML 简报。

推送（邮件/企微）不在此模块内，沿用现有 WorkBuddy 自动化任务。
"""

from .models import Notice
from .pipeline import run_pipeline

__all__ = ["Notice", "run_pipeline"]

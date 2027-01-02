"""统一数据模型：一条「遴选招标代理机构」公告 + 情报字段 + 招标人尽调八项。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Notice:
    """一条招标代理机构遴选机会（或状态变更），及其招标人尽调信息。"""

    title: str
    url: str                          # 真实原发布URL（非跳转链）
    publish_date: date
    source: str
    snippet: str = ""
    location: str = ""
    owner_name: str = ""

    # ---- 全口径分类与检索维度 ----
    category: str = "未分类"           # 政府采购 / 工程建设 / 未分类
    owner_type: str = "待核实"         # 政府机关 / 事业单位 / 高校 / 医院 / 国企央企
    status: str = "新增"               # 新增 / 状态变更·结果 / 状态变更·异常
    is_core: bool = True               # 是否核心代理遴选机会（非关联类/项目层面招标）
    coverage_dims: list[str] = field(default_factory=list)  # 命中的检索层/平台维度

    # ---- 情报字段（用户规定必提取） ----
    select_method: str = ""            # 遴选方式
    service_period: str = ""           # 服务期
    incumbent_agents: str = ""         # 上期 / 入围代理机构名单
    dept_contact: str = ""             # 经办部门与联系人
    key_dates: str = ""                # 报名 / 开标时间
    qualification: str = ""            # 关键资格门槛
    entry_point: str = ""              # 切入要点

    # ---- 来源质量标记 ----
    raw_domain: str = ""
    is_paid: bool = False
    is_official: bool = False
    official_backtrack: str = ""       # 聚合源回溯到的官方源URL
    date_verified: bool = True         # 发布日期是否页面明文核实
    needs_official_recheck: bool = False  # 聚合源线索须标注「以官方源复核」

    # ---- 官网连接抓取到的一手正文 ----
    official_text: str = ""

    # ---- 尽调八项（每项附来源，evidence 汇总可点击溯源链接） ----
    d1_dept: str = ""
    d2_dept_leader: str = ""
    d3_parent_org: str = ""
    d4_parent_leader: str = ""
    d5_agents_1y: str = ""
    d6_projects_1y: str = ""
    d7_amounts_1y: str = ""
    d8_analysis: str = ""
    evidence: list[str] = field(default_factory=list)

    analyzed: bool = False
    analysis_raw: str = ""

    @property
    def uid(self) -> str:
        from . import config
        return config.normalize_key(self.title)

    @property
    def primary_url(self) -> str:
        """优先官方源链接，其次回溯链接，最后原始URL。"""
        if self.is_official and self.url:
            return self.url
        return self.official_backtrack or self.url

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "primary_url": self.primary_url,
            "publish_date": self.publish_date.isoformat(),
            "source": self.source,
            "snippet": self.snippet,
            "location": self.location,
            "owner_name": self.owner_name,
            "classification": {
                "category": self.category,
                "owner_type": self.owner_type,
                "status": self.status,
                "is_core": self.is_core,
                "coverage_dims": self.coverage_dims,
            },
            "情报字段": {
                "遴选方式": self.select_method,
                "服务期": self.service_period,
                "上期或入围代理机构": self.incumbent_agents,
                "经办部门与联系人": self.dept_contact,
                "报名或开标时间": self.key_dates,
                "关键资格门槛": self.qualification,
                "切入要点": self.entry_point,
            },
            "source_quality": {
                "domain": self.raw_domain,
                "is_official": self.is_official,
                "is_paid_aggregator": self.is_paid,
                "official_backtrack": self.official_backtrack,
                "date_verified": self.date_verified,
                "needs_official_recheck": self.needs_official_recheck,
            },
            "尽调": {
                "1_负责部门": self.d1_dept,
                "2_部门领导": self.d2_dept_leader,
                "3_上级单位": self.d3_parent_org,
                "4_上级主管领导": self.d4_parent_leader,
                "5_近一年代理公司": self.d5_agents_1y,
                "6_近一年招标项目": self.d6_projects_1y,
                "7_中标金额": self.d7_amounts_1y,
                "8_分析数据": self.d8_analysis,
                "来源链接": self.evidence,
            },
            "analyzed": self.analyzed,
        }

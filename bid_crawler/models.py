"""统一数据模型：一条代理机构遴选机会 + 对招标人（业主）的尽调八项。"""

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Notice:
    """一条"遴选招标代理机构"公告，及其招标人尽调信息。"""

    title: str
    url: str                          # 真实原发布URL（非跳转链）
    publish_date: date
    source: str
    snippet: str = ""
    location: str = ""
    owner_name: str = ""

    # 来源质量标记
    raw_domain: str = ""              # 真实URL域名
    is_paid: bool = False             # 是否收费聚合站
    is_official: bool = False         # 是否官方源(gov/edu/ggzy)
    official_backtrack: str = ""      # 回溯到的官方源URL（若原为收费站）
    date_verified: bool = True        # 发布日期是否来自页面明文（False=推测为当日，不进简报）

    # 官网连接抓取到的一手正文（用于尽调）
    official_text: str = ""

    # 尽调八项（每项含"值 + 来源URL"）
    d1_dept: str = ""
    d2_dept_leader: str = ""
    d3_parent_org: str = ""
    d4_parent_leader: str = ""
    d5_agents_1y: str = ""
    d6_projects_1y: str = ""
    d7_amounts_1y: str = ""
    d8_analysis: str = ""
    evidence: list[str] = field(default_factory=list)  # 尽调来源URL清单

    analyzed: bool = False
    analysis_raw: str = ""

    @property
    def uid(self) -> str:
        # 用归一化键做跨引擎/跨转载去重
        from . import config
        return config.normalize_key(self.title)

    def to_dict(self) -> dict:
        return {
            "title": self.title, "url": self.url,
            "publish_date": self.publish_date.isoformat(),
            "source": self.source, "snippet": self.snippet,
            "location": self.location, "owner_name": self.owner_name,
            "source_quality": {
                "domain": self.raw_domain,
                "is_official": self.is_official,
                "is_paid_aggregator": self.is_paid,
                "official_backtrack": self.official_backtrack,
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

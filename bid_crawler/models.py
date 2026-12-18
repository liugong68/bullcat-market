"""统一数据模型：一条代理机构遴选机会 + 对招标人（业主）的尽调八项。"""

from dataclasses import dataclass
from datetime import date


@dataclass
class Notice:
    """一条"遴选招标代理机构"公告，及其招标人尽调信息。"""

    # --- 公告本身 ---
    title: str
    url: str
    publish_date: date
    source: str                      # 来源平台/站点
    snippet: str = ""                # 搜索摘要
    location: str = ""               # 地市
    owner_name: str = ""             # 招标人/采购人（业主单位）名称，从标题/摘要提取

    # --- 对招标人/采购人的尽调八项 ---
    d1_dept: str = ""                # 1. 负责部门
    d2_dept_leader: str = ""         # 2. 负责部门的领导
    d3_parent_org: str = ""          # 3. 上级单位
    d4_parent_leader: str = ""       # 4. 上级单位主管领导
    d5_agents_1y: str = ""           # 5. 近一年为其服务的代理公司
    d6_projects_1y: str = ""         # 6. 近一年的招标项目
    d7_amounts_1y: str = ""          # 7. 中标金额
    d8_analysis: str = ""            # 8. 基于上述的分析数据

    analyzed: bool = False
    analysis_raw: str = ""

    @property
    def uid(self) -> str:
        return f"{self.source}::{self.title}"

    def to_dict(self) -> dict:
        return {
            "title": self.title, "url": self.url,
            "publish_date": self.publish_date.isoformat(),
            "source": self.source, "snippet": self.snippet,
            "location": self.location, "owner_name": self.owner_name,
            "尽调": {
                "1_负责部门": self.d1_dept,
                "2_部门领导": self.d2_dept_leader,
                "3_上级单位": self.d3_parent_org,
                "4_上级主管领导": self.d4_parent_leader,
                "5_近一年代理公司": self.d5_agents_1y,
                "6_近一年招标项目": self.d6_projects_1y,
                "7_中标金额": self.d7_amounts_1y,
                "8_分析数据": self.d8_analysis,
            },
            "analyzed": self.analyzed,
        }

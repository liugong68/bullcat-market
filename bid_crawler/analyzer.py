"""分析模块：对招标人/采购人（业主单位）做尽调八项。

尽调八项（用户明确指定，逐项必做）：
1. 负责部门
2. 负责部门的领导
3. 上级单位
4. 上级单位主管领导
5. 近一年为其服务的代理公司
6. 近一年的招标项目
7. 中标金额
8. 基于上述的分析数据

信息边界：仅用公开渠道；领导信息未披露标注"未披露·需核实"，严禁编造人名。
方法：先对每个业主做补充检索（360），把公开线索喂给模型整理；搜不到的字段
明确标注。模型知识仅用于推断隶属关系等常识，不编造具体人名与金额。
"""

import json
import logging
import os
import re
import time
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup
from tokenhub import TokenHubClient

from . import config
from .models import Notice

logger = logging.getLogger(__name__)

ANALYSIS_MODEL = os.environ.get("BID_ANALYSIS_MODEL", "deepseek-v4.1-flash-1214")
MAX_TOKENS = 1800

SYSTEM = """你是辽宁招标情报尽调助手，服务于一家招标代理公司。
任务：针对给定的业主单位（招标人/采购人），基于提供的公开检索线索，输出结构化尽调信息。

严格要求：
1. 只输出一个合法 JSON 对象，不要输出解释文字、不要代码块标记。
2. 字段值必须来自"公开检索线索"或行业常识（如某大学的主管单位）。
3. 具体人名、金额、项目名：只有线索里明确出现才填写；否则填"公开渠道未披露·需核实"。严禁编造人名和金额。
4. 隶属关系、单位性质等可基于常识合理判断，但要在值后标注"（据公开信息）"。
5. 第8项分析数据要基于前7项给出：该业主的业务规模、代理机会价值、文星切入建议。

JSON 字段（键名固定）：
{
  "业主单位": "标准全称",
  "负责部门": "",
  "部门领导": "",
  "上级单位": "",
  "上级主管领导": "",
  "近一年代理公司": "",
  "近一年招标项目": "",
  "中标金额": "",
  "分析数据": ""
}
"""


def _search_owner(owner: str, max_results: int = 8) -> str:
    """对业主做补充检索，返回公开线索文本。"""
    if not owner or len(owner) < 3:
        return ""
    queries = [
        f"{owner} 上级主管单位",
        f"{owner} 招标代理机构 遴选",
        f"{owner} 招标 中标金额 2025 2026",
    ]
    clues = []
    sess = requests.Session()
    for q in queries:
        try:
            r = sess.get(config.SOGOU_BASE + quote(q), headers=config.HEADERS,
                         timeout=config.REQUEST_TIMEOUT)
            soup = BeautifulSoup(r.text, "html.parser")
            for h3 in soup.select("h3")[:max_results]:
                block = h3.find_parent("li") or h3.parent
                title = h3.get_text(" ", strip=True)
                if not title:
                    continue
                desc = ""
                if block:
                    p = block.find(["p", "div"], class_=lambda c: c and ("desc" in c or "res-desc" in c))
                    desc = p.get_text(" ", strip=True)[:180] if p else ""
                clues.append(f"- {title} {desc}")
        except Exception as exc:
            logger.warning("[analyzer] 业主检索失败 q=%s: %s", q, exc)
        time.sleep(config.REQUEST_DELAY)
    return "\n".join(clues[:30])


def _parse_json(raw: str) -> dict:
    if not raw:
        return {}
    text = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    else:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e > s:
            text = text[s:e + 1]
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else {}
    except json.JSONDecodeError:
        return {}


def analyze_notice(notice: Notice, client: TokenHubClient | None = None) -> Notice:
    """对一条机会的业主做尽调八项，填充 Notice。"""
    client = client or TokenHubClient(model=ANALYSIS_MODEL)
    owner = notice.owner_name or notice.title[:30]

    # 补充检索公开线索
    clues = _search_owner(owner)
    context = (
        f"业主单位：{owner}\n"
        f"所在地区：{notice.location}\n"
        f"关联公告：{notice.title}\n"
        f"公告摘要：{notice.snippet[:300]}\n\n"
        f"【公开检索线索】\n{clues if clues else '（未检索到额外公开线索，请基于单位常识判断隶属关系，其余标注未披露）'}"
    )

    raw = ""
    for attempt in range(3):  # 偶发空响应重试
        try:
            raw = client.chat(context, system=SYSTEM, max_tokens=MAX_TOKENS)
            if raw and raw.strip():
                break
        except Exception as exc:
            logger.error("[analyzer] 模型调用失败 %s: %s", owner, exc)
        time.sleep(1)

    data = _parse_json(raw)
    notice.analysis_raw = raw
    if not data:
        notice.d8_analysis = "公开渠道未披露·需核实（分析生成失败）"
        return notice

    notice.d1_dept = str(data.get("负责部门", "公开渠道未披露·需核实"))
    notice.d2_dept_leader = str(data.get("部门领导", "公开渠道未披露·需核实"))
    notice.d3_parent_org = str(data.get("上级单位", "公开渠道未披露·需核实"))
    notice.d4_parent_leader = str(data.get("上级主管领导", "公开渠道未披露·需核实"))
    notice.d5_agents_1y = str(data.get("近一年代理公司", "公开渠道未披露·需核实"))
    notice.d6_projects_1y = str(data.get("近一年招标项目", "公开渠道未披露·需核实"))
    notice.d7_amounts_1y = str(data.get("中标金额", "公开渠道未披露·需核实"))
    notice.d8_analysis = str(data.get("分析数据", ""))
    if data.get("业主单位"):
        notice.owner_name = str(data["业主单位"])
    notice.analyzed = True
    return notice


def analyze_all(notices: list[Notice], client: TokenHubClient | None = None,
                limit: int | None = None) -> list[Notice]:
    client = client or TokenHubClient(model=ANALYSIS_MODEL)
    targets = notices[:limit] if limit else notices
    for i, n in enumerate(targets, 1):
        logger.info("[analyzer] 尽调 %d/%d: %s", i, len(targets), n.title[:40])
        analyze_notice(n, client)
    return notices

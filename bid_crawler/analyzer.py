"""分析模块：对招标人/采购人（业主）做尽调八项，强调【可操作性】。

用户明确要求（勿忘）：
- 尽调八项：负责部门/部门领导/上级单位/上级主管领导/近一年代理公司/
  近一年招标项目/中标金额/分析数据。
- 信息必须有可操作性，不能是空话：每条结论尽量附来源URL；领导/金额
  只有公开披露才填，未披露标注"未披露·需核实"，严禁编造。
- 第8项必须是给总经理的可执行动作：找谁、何时切入、怎么切入、竞争态势。

方法：
1. 官网连接已由 official.enrich_notice 抓取一手正文与事实（联系人/部门/
   代理公司/金额/截止日期）→ 作为最强证据。
2. 对每个业主再做定向检索（上级单位/近一年代理/中标项目），抓取线索与URL。
3. 把"一手事实 + 检索线索 + 来源URL"喂给模型整理成八项，要求每条带来源。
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

from . import config, official
from .models import Notice

logger = logging.getLogger(__name__)

ANALYSIS_MODEL = os.environ.get("BID_ANALYSIS_MODEL", "deepseek-v4.1-flash-1214")
MAX_TOKENS = 2200

SYSTEM = """你是辽宁文星招投标代理有限公司总经理的尽调助手。
任务：基于提供的【官网一手事实】和【公开检索线索】，输出对该业主单位的可操作尽调。

铁律：
1. 只输出一个合法 JSON 对象，无解释文字、无代码块标记。
2. 每条字段值后必须附来源：格式为 "内容【来源:域名或URL】"。
   来自官网一手事实的标注【来源:官网原文】，来自检索线索的标注该线索URL。
3. 具体人名、金额、项目名：只有线索/事实里明确出现才填写；否则填"公开渠道未披露·需核实"。严禁编造。
4. 隶属关系等常识判断填值后标注"（据公开信息）"。
5. 第8项"分析数据"必须可操作，包含：①业务价值判断 ②关键时间窗口
   ③建议对接人/部门 ④切入策略与竞争态势。不要空话套话。

JSON 字段（键名固定）：
{
  "业主单位": "",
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


def _search_owner(owner: str, max_results: int = 6) -> list[dict]:
    """对业主做定向检索，返回带URL的线索。"""
    if not owner or len(owner) < 3:
        return []
    queries = [
        f"{owner} 上级主管单位",
        f"{owner} 招标代理 中标 2025 2026",
        f"{owner} 采购 招标项目 中标金额",
    ]
    clues = []
    sess = requests.Session()
    for q in queries:
        try:
            r = sess.get(config.ENGINES["360"].format(q=quote(q)),
                         headers=config.HEADERS_MOBILE, timeout=config.REQUEST_TIMEOUT)
            from .sources.multi_engine import _parse_360
            notes = _parse_360(r.text, __import__("datetime").date.today())
            for n in notes[:max_results]:
                clues.append({"title": n.title, "url": n.url, "snippet": n.snippet[:160]})
        except Exception as exc:
            logger.warning("[analyzer] 业主检索失败 %s: %s", q, exc)
        time.sleep(config.REQUEST_DELAY)
    return clues[:18]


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
    """对一条机会的业主做尽调八项（可操作版）。"""
    client = client or TokenHubClient(model=ANALYSIS_MODEL)
    owner = notice.owner_name or notice.title[:30]

    # 1) 官网一手事实（enrich 已填充 official_text 与 _facts）
    if not getattr(notice, "_facts", None):
        official.enrich_notice(notice)
    facts = getattr(notice, "_facts", {}) or {}
    fact_lines = []
    for k, vals in facts.items():
        if vals:
            fact_lines.append(f"- {k}: {'; '.join(map(str, vals))}")
    official_block = "\n".join(fact_lines) if fact_lines else "（未抓到官网一手正文）"
    if notice.official_backtrack:
        official_block += f"\n- 回溯官方源: {notice.official_backtrack}"

    # 2) 定向检索线索（带URL）
    clues = _search_owner(owner)
    clue_lines = []
    for c in clues:
        src = urlparse_domain(c["url"])
        clue_lines.append(f"- {c['title']} {c['snippet']} 【来源:{src}】{c['url']}")
    clue_block = "\n".join(clue_lines) if clue_lines else "（未检索到额外公开线索）"

    context = (
        f"业主单位：{owner}\n"
        f"所在地区：{notice.location}\n"
        f"关联公告：{notice.title}\n"
        f"公告摘要：{notice.snippet[:250]}\n\n"
        f"【官网一手事实（最强证据）】\n{official_block}\n\n"
        f"【公开检索线索（含来源URL）】\n{clue_block}"
    )

    raw = ""
    for attempt in range(3):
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
        notice.d8_analysis = "公开渠道未披露·需核实（尽调生成失败，请人工复核）"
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

    # 汇集来源URL：官网原文 + 回溯URL + 检索线索URL
    ev = []
    if notice.official_backtrack:
        ev.append(notice.official_backtrack)
    elif notice.is_official and notice.url:
        ev.append(notice.url)
    elif notice.url:
        ev.append(notice.url)
    ev += [c["url"] for c in clues if c.get("url")]
    notice.evidence = list(dict.fromkeys(ev))[:12]
    notice.analyzed = True
    return notice


def urlparse_domain(url: str) -> str:
    try:
        from urllib.parse import urlparse
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def analyze_all(notices: list[Notice], client: TokenHubClient | None = None,
                limit: int | None = None) -> list[Notice]:
    client = client or TokenHubClient(model=ANALYSIS_MODEL)
    targets = notices[:limit] if limit else notices
    for i, n in enumerate(targets, 1):
        logger.info("[analyzer] 官网连接+尽调 %d/%d: %s", i, len(targets), n.title[:40])
        analyze_notice(n, client)
    return notices

"""分析模块：情报字段抽取 + 招标人（业主）尽调八项 + 文星适配度分析。

用户明确要求（勿忘）：
- 尽调八项：负责部门 / 部门领导 / 上级单位 / 上级主管领导 /
  近一年为其服务的代理公司 / 近一年招标项目 / 中标金额 / 相关分析。
- 情报字段：遴选方式、服务期、上期/入围代理名单、经办部门与联系人、
  报名/开标时间、关键资格门槛、切入要点。
- 信息边界：仅汇总公开信息用于合法市场竞争；联系人仅限公告/公开渠道披露；
  领导信息未披露一律标注「公告未披露·需核实」，严禁编造人名。
- 每条公告及每条代理合作记录必须附可点击溯源链接。

方法：
1. official.enrich_notice 抓取官网一手正文与事实，作为最强证据；
2. 规则抽取公告级情报字段（方式/期限/门槛/节点/入围代理）；
3. 对业主做六组定向公开检索（隶属/领导/代理/项目/金额/状态）；
4. 结合《辽宁文星招投标代理有限公司_能力档案.md》由模型生成八项尽调与适配度。
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date
from urllib.parse import urlparse

import requests

from tokenhub import TokenHubClient

from . import config, official
from .models import Notice

logger = logging.getLogger(__name__)

ANALYSIS_MODEL = os.environ.get("BID_ANALYSIS_MODEL", "deepseek-v4.1-flash-1214")
MAX_TOKENS = 2600
UNKNOWN = "公告未披露·需核实"

SYSTEM = """你是辽宁文星招投标代理有限公司总经理的市场情报尽调助手。
任务：基于【公告一手事实】和【公开检索线索】，输出该业主单位的可操作尽调与文星适配度分析。

铁律（最高优先级）：
1. 只输出一个合法 JSON 对象，无解释文字、无代码块标记。
2. 每条字段值后必须附可点击来源 URL，格式："内容【来源:完整URL】"。
   来自官网一手正文的标注【来源:公告原文 URL】；来自检索线索的附该线索 URL。
3. 具体人名、金额、项目名、代理公司名称：只有事实或线索里明确出现才填写；
   否则一律填"公告未披露·需核实"。严禁编造人名、金额、公司名、领导职务。
4. 隶属关系等公开常识判断填值后标注"（据公开信息）"并附线索依据；口径冲突标注"以官方源复核"。
5. 每项"近一年代理公司"须尽量列出可点击溯源链接；没有则填"公告未披露·需核实"。
6. "相关分析"必须可操作，包含：
   ①业务价值与文星适配度（结合能力档案：水利A级、政府采购全类别、工程招标、医疗/高校/税务/国企业绩、沈阳总部+大连分公司）；
   ②报名/开标关键时间窗口与紧急度；
   ③建议对接部门/公开联系人（未披露写"公告未披露·需核实"）；
   ④竞争态势与切入策略；
   ⑤资格门槛与材料准备要点。不要空话套话。

JSON 字段（键名固定）：
{
  "业主单位": "", "负责部门": "", "部门领导": "", "上级单位": "",
  "上级主管领导": "", "近一年代理公司": "", "近一年招标项目": "",
  "中标金额": "", "相关分析": "",
  "遴选方式": "", "服务期": "", "经办部门与联系人": "",
  "报名或开标时间": "", "关键资格门槛": "", "切入要点": ""
}
"""

RE_METHOD = re.compile(r"(公开招标|邀请招标|竞争性磋商|竞争性谈判|询价|比选|遴选|框架协议|综合评分法|最低评标价法|抽签|随机抽取)")
RE_PERIOD = re.compile(r"(?:服务期|服务期限|履约期限|入围期限|有效期)[:：\s]{0,6}([^。；;]{2,40})")
RE_QUAL = re.compile(r"(?:资格要求|资格条件|供应商资格|投标人资格|报名条件)[:：\s]{0,6}([^。；;]{6,160})")
RE_DATE_RANGE = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})\s*(?:日)?\s*(?:至|到|~|-|—)\s*(20\d{2})?[-年/]?(\d{1,2})?[-月/]?(\d{1,2})?")


def _load_profile_brief() -> str:
    """提取文星能力档案的核心适配基准（不整篇塞入 prompt）。"""
    p = config.PROFILE_PATH
    if not p.exists():
        return "（能力档案缺失，按政府采购全类别+工程招标+水利A级基准判断）"
    txt = p.read_text(encoding="utf-8", errors="ignore")
    start = txt.find("## 四、适配度判断基准")
    end = txt.find("## 五、使用须知")
    brief = txt[start:end].strip() if start != -1 and end != -1 else txt[:1200]
    return brief[:1800]


def extract_intel_fields(notice: Notice, text: str = "") -> None:
    """规则抽取公告级情报字段；抽不到保持空，由模型阶段补齐。"""
    t = text or notice.official_text or (notice.title + " " + notice.snippet)
    if not t:
        return
    if not notice.select_method:
        methods = list(dict.fromkeys(RE_METHOD.findall(t)))[:4]
        if methods:
            notice.select_method = " / ".join(methods)
    if not notice.service_period:
        terms = list(dict.fromkeys(x.strip() for x in RE_PERIOD.findall(t)))[:2]
        if terms:
            notice.service_period = "；".join(terms)
    if not notice.qualification:
        quals = list(dict.fromkeys(x.strip() for x in RE_QUAL.findall(t)))[:2]
        if quals:
            notice.qualification = "；".join(quals)
    if not notice.key_dates:
        dates = []
        for m in RE_DATE_RANGE.finditer(t):
            y1, m1, d1 = m.group(1), int(m.group(2)), int(m.group(3))
            y2 = m.group(4) or y1
            m2 = int(m.group(5)) if m.group(5) else m1
            d2 = int(m.group(6)) if m.group(6) else d1
            dates.append(f"{y1}-{m1:02d}-{d1:02d} ~ {y2}-{m2:02d}-{d2:02d}")
            if len(dates) >= 2:
                break
        if dates:
            notice.key_dates = "；".join(dates)
    facts = getattr(notice, "_facts", {}) or {}
    if not notice.incumbent_agents and facts.get("中选代理"):
        notice.incumbent_agents = "、".join(facts["中选代理"][:8])
    if not notice.dept_contact:
        ways = []
        if facts.get("联系人"):
            ways.append("联系人：" + "/".join(facts["联系人"][:2]))
        if facts.get("电话"):
            ways.append("电话：" + "/".join(facts["电话"][:2]))
        if facts.get("邮箱"):
            ways.append("邮箱：" + facts["邮箱"][0])
        if ways:
            notice.dept_contact = "；".join(ways)


def _search_owner(owner: str, today: date, max_per_query: int = 5) -> list[dict]:
    """对业主做六组定向公开检索，覆盖隶属、领导、近一年代理、项目、金额、状态。"""
    from .sources import multi_engine
    if not owner or len(owner) < 3:
        return []
    queries = [
        f"{owner} 上级主管单位 隶属 领导分工",
        f"{owner} 负责部门 主任 局长 联系人 公告",
        f"{owner} 招标代理机构 中标 2026",
        f"{owner} 招标项目 中标金额 2026",
        f"{owner} 代理机构 遴选 OR 入围 OR 结果 OR 终止",
    ]
    win_start = date(today.year, max(1, today.year - 1), 1)
    specs = [config.QuerySpec(q=q, layer="尽调-定向") for q in queries]
    clues: list[dict] = []
    sess = requests.Session()
    for i, spec in enumerate(specs):
        engine = list(config.ENGINES.keys())[i % len(config.ENGINES)]
        for n in multi_engine.fetch_one(spec.q, win_start, today, engine, spec, sess)[:max_per_query]:
            if n.url:
                clues.append({"title": n.title, "url": n.url, "snippet": n.snippet[:180]})
        time.sleep(config.REQUEST_DELAY)
    # 去重并限量，保留链接
    seen, out = set(), []
    for c in clues:
        if c["url"] in seen:
            continue
        seen.add(c["url"])
        out.append(c)
    return out[:20]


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


def urlparse_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def _fallback_analysis(notice: Notice) -> str:
    """模型不可用时的规则化可操作结论（不编造人名/金额）。"""
    parts = [
        f"业务价值：{notice.owner_type}业主，{notice.category}类{notice.status}，"
        f"公开来源：{notice.primary_url or '以官方源复核'}。",
        f"关键窗口：{notice.key_dates or '公告未披露·需核实'}。",
        f"对接路径：{notice.dept_contact or UNKNOWN}；部门领导与分管领导：{UNKNOWN}。",
        f"门槛：{notice.qualification or UNKNOWN}。",
        "切入建议：核验辽宁政府采购网/辽宁省招标投标监管网/辽宁建设工程信息网备案齐全，"
        "按公告要求准备材料并在截止前递交；聚合源线索须以官方源复核。",
    ]
    return "；".join(parts)


def analyze_notice(notice: Notice, client: TokenHubClient | None = None,
                   today: date | None = None) -> Notice:
    """对一条公告做情报字段抽取 + 招标人尽调八项 + 文星适配度分析。"""
    today = today or date.today()
    if not getattr(notice, "_facts", None):
        official.enrich_notice(notice)
    facts = getattr(notice, "_facts", {}) or {}
    extract_intel_fields(notice)

    fact_lines = [f"- {k}: {'; '.join(map(str, vals))}"
                  for k, vals in facts.items() if vals]
    official_block = "\n".join(fact_lines) or "（未抓到官网一手正文）"
    if notice.primary_url:
        official_block += f"\n- 公告链接: {notice.primary_url}"
    if notice.official_backtrack:
        official_block += f"\n- 回溯官方源: {notice.official_backtrack}"

    owner = notice.owner_name or notice.title[:30]
    clues = _search_owner(owner, today)
    clue_lines = [
        f"- {c['title']} {c['snippet']} 【来源:{urlparse_domain(c['url'])}】{c['url']}"
        for c in clues
    ]
    clue_block = "\n".join(clue_lines) or "（未检索到额外公开线索）"

    context = (
        f"业主单位：{owner}\n"
        f"单位类型：{notice.owner_type}｜项目类别：{notice.category}｜地区：{notice.location}\n"
        f"公告状态：{notice.status}｜发布日期：{notice.publish_date}\n"
        f"关联公告：{notice.title}\n公告摘要：{notice.snippet[:300]}\n\n"
        f"【已抽取情报字段】\n遴选方式：{notice.select_method or '未抽取'}｜"
        f"服务期：{notice.service_period or '未抽取'}｜"
        f"上期/入围代理：{notice.incumbent_agents or '未抽取'}｜"
        f"经办与联系：{notice.dept_contact or '未抽取'}｜"
        f"报名开标时间：{notice.key_dates or '未抽取'}｜"
        f"资格门槛：{notice.qualification or '未抽取'}\n\n"
        f"【公告一手事实（最强证据）】\n{official_block}\n\n"
        f"【公开检索线索（含来源URL）】\n{clue_block}\n\n"
        f"【文星能力档案·适配度基准】\n{_load_profile_brief()}"
    )

    raw = ""
    if client is not None:
        for _ in range(3):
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
        notice.d8_analysis = _fallback_analysis(notice)
        notice.evidence = list(dict.fromkeys(
            ([notice.primary_url] if notice.primary_url else []) + [c["url"] for c in clues]
        ))[:15]
        notice.analyzed = True
        return notice

    notice.d1_dept = str(data.get("负责部门") or UNKNOWN)
    notice.d2_dept_leader = str(data.get("部门领导") or UNKNOWN)
    notice.d3_parent_org = str(data.get("上级单位") or UNKNOWN)
    notice.d4_parent_leader = str(data.get("上级主管领导") or UNKNOWN)
    notice.d5_agents_1y = str(data.get("近一年代理公司") or UNKNOWN)
    notice.d6_projects_1y = str(data.get("近一年招标项目") or UNKNOWN)
    notice.d7_amounts_1y = str(data.get("中标金额") or UNKNOWN)
    notice.d8_analysis = str(data.get("相关分析") or _fallback_analysis(notice))

    for field_name, key in (
        ("select_method", "遴选方式"), ("service_period", "服务期"),
        ("dept_contact", "经办部门与联系人"), ("key_dates", "报名或开标时间"),
        ("qualification", "关键资格门槛"), ("entry_point", "切入要点"),
    ):
        if not getattr(notice, field_name) and data.get(key):
            setattr(notice, field_name, str(data[key]))
    if not notice.incumbent_agents and data.get("近一年代理公司"):
        notice.incumbent_agents = str(data["近一年代理公司"])
    if data.get("业主单位"):
        notice.owner_name = str(data["业主单位"])

    ev = []
    if notice.primary_url:
        ev.append(notice.primary_url)
    if notice.official_backtrack and notice.official_backtrack not in ev:
        ev.append(notice.official_backtrack)
    ev += [c["url"] for c in clues if c.get("url")]
    notice.evidence = list(dict.fromkeys(ev))[:15]
    notice.analyzed = True
    return notice


def analyze_all(notices: list[Notice], client: TokenHubClient | None = None,
                limit: int | None = None, today: date | None = None) -> list[Notice]:
    targets = notices[:limit] if limit else notices
    for i, n in enumerate(targets, 1):
        logger.info("[analyzer] 尽调 %d/%d: %s", i, len(targets), n.title[:40])
        analyze_notice(n, client, today=today)
    return notices

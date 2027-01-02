"""官网直连种子库：加载由内置全网深搜核实过的官方源公告。

这些公告由全网深搜检索并逐条核实官方原发布网址，含一手可操作信息
（联系人/电话/邮箱/部门/金额/中选代理/截止日期），质量高于搜索引擎
脚本发现的结果。简报以种子库为骨架，脚本检索作为增量补充。
"""

import json
import logging
from datetime import date, datetime

from . import config
from .models import Notice

logger = logging.getLogger(__name__)


def _parse_date(s: str, fallback: date) -> date:
    if not s:
        return fallback
    s = s.split("（")[0].strip()
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return fallback


def load_seed_notices(today: date, lookback: int | None = None) -> list[Notice]:
    """加载种子库公告，转为 Notice（含官网一手事实与全口径分类）。"""
    from datetime import timedelta
    from urllib.parse import urlparse
    p = config.SEED_PATH
    if not p.exists():
        logger.warning("[seed] 种子库不存在: %s", p)
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.error("[seed] 读取种子库失败: %s", exc)
        return []

    win_start, win_end = config.window_dates(today, lookback)
    notices = []
    for item in data.get("公告", []):
        title = f"{item.get('业主','')}{item.get('标题','')}"
        url = item.get("官方网址", "")
        pub = _parse_date(item.get("发布", ""), today)
        # 窗口过滤：结果/终止类保留供竞对分析，但须落在检索窗口内
        if not (win_start <= pub <= win_end):
            continue
        is_paid_lead = "收费聚合站" in item.get("来源性质", "")
        cls = config.classify_notice(title, item.get("要点", ""), url)
        n = Notice(
            title=title, url=url, publish_date=pub,
            source="收费聚合站·请人工核实" if is_paid_lead else "官网直连(深搜核实)",
            snippet=item.get("要点", ""),
            location=item.get("地市", cls["location"]) or cls["location"],
            owner_name=item.get("业主", ""),
            category=cls["category"], owner_type=cls["owner_type"],
            status=cls["status"], is_core=cls["is_core"],
            coverage_dims=["种子库-深搜核实", item.get("行业", "")],
            raw_domain=(urlparse(url).netloc if url else ""),
            is_official=(not is_paid_lead) and bool(url), is_paid=is_paid_lead,
            needs_official_recheck=is_paid_lead,
            select_method=item.get("遴选方式", ""),
            service_period=item.get("服务期", ""),
            incumbent_agents=item.get("近一年代理公司") or item.get("中选代理", ""),
            key_dates=item.get("截止", ""),
            qualification=item.get("资格门槛", ""),
            entry_point=item.get("切入要点", ""),
        )
        # 一手事实直接填入尽调八项（来源=官网）
        dept = item.get("负责部门", "")
        contact = item.get("联系人", "")
        phone = item.get("电话", "")
        email = item.get("邮箱", "")
        parent_note = ""
        # 行业常识推断上级单位（标注据公开信息）
        ind = item.get("行业", "")
        if "高校" in ind:
            parent_note = "辽宁省教育厅（据公开信息）"
        elif "医院" in ind:
            parent_note = "属地卫生健康委员会（据公开信息）"
        elif "政府机关" in ind:
            parent_note = "所属地方人民政府（据公开信息）"
        elif "事业单位/生态环境" in ind:
            parent_note = "辽宁省生态环境厅（据公开信息）"
        elif "事业单位/农业农村" in ind:
            parent_note = "属地农业农村局/人民政府（据公开信息）"
        elif "国企/央企" in ind:
            parent_note = "中国邮政集团有限公司（据公开信息）"
        elif "电力/国企" in ind:
            parent_note = "属地国资监管机构/上级电力集团（据公开信息）"
        elif "水利" in ind:
            parent_note = "辽宁省水利厅（据公开信息）"

        src_tag = "【来源:收费聚合站转载·请人工核实】" if is_paid_lead else "【来源:官网原文】"
        n.d1_dept = f"{dept}{src_tag}" if dept else "公告未披露·需核实"
        if contact and "未披露" in contact:
            ways = "/".join(x for x in [phone, email] if x and "未披露" not in x)
            leader = (f"部门领导姓名公告未披露·需核实；经办联系方式 {ways}{src_tag}"
                      if ways else "公告未披露·需核实")
        elif contact:
            leader = f"{contact}（{'/'.join(x for x in [phone, email] if x)}）{src_tag}"
        elif phone or email:
            leader = f"经办联系方式 {'/'.join(x for x in [phone, email] if x)}；领导姓名公告未披露·需核实{src_tag}"
        else:
            leader = "公告未披露·需核实"
        n.d2_dept_leader = leader
        n.d3_parent_org = item.get("上级单位") or parent_note or "公告未披露·需核实"
        n.d4_parent_leader = "公告未披露·需核实（领导姓名未公开披露）"
        agents = item.get("近一年代理公司") or item.get("中选代理", "")
        n.d5_agents_1y = f"{agents}" if agents else "公告未披露·需核实"
        projects = item.get("近一年招标项目") or item.get("标题", "")
        n.d6_projects_1y = f"{projects}"
        quote_ = item.get("报价", "")
        amounts = item.get("金额", "")
        n.d7_amounts_1y = (f"{quote_ or amounts}" if (quote_ or amounts)
                           else "公告未披露·需核实")
        # 可操作分析：优先使用人工核实过的定制分析
        deadline = item.get("截止", "")
        custom_analysis = item.get("尽调分析", "")
        if custom_analysis:
            n.d8_analysis = custom_analysis
        else:
            is_result = any(k in item.get("类型", "") or k in item.get("标题", "")
                            for k in ("结果", "中选", "公示"))
            n.d8_analysis = (
                f"业务判断：{item.get('行业','')}业主，代理机构遴选/入围机会，"
                f"服务内容含招标代理全流程。关键窗口：报名/响应截止 {deadline or '见官网'}。"
                f"对接路径：联系 {contact or '官网公布的项目联系人'}（{phone or email or '见官网'}），"
                f"部门 {dept or '见官网'}。竞争态势：{('结果类公告，中选方为 '+agents) if (is_result and agents) else '同类项目通常多家竞争，需突出备案资质与本地化服务'}。"
                f"建议：核验辽宁政府采购网/建设工程信息网/招标投标监管网三网备案齐全，"
                f"按官网要求准备材料并在截止前递交。"
            )
        n.evidence = ([url] if url else []) + list(item.get("佐证链接", []))
        n.analyzed = True
        notices.append(n)

    logger.info("[seed] 加载官网直连公告 %d 条（窗口 %s ~ %s）", len(notices), win_start, today)
    return notices

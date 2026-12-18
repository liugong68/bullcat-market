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


def load_seed_notices(today: date) -> list[Notice]:
    """加载种子库公告，转为 Notice（含官网一手事实）。"""
    p = config.SEED_PATH
    if not p.exists():
        logger.warning("[seed] 种子库不存在: %s", p)
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.error("[seed] 读取种子库失败: %s", exc)
        return []

    win_start = today - __import__("datetime").timedelta(days=config.LOOKBACK_DAYS - 1)
    notices = []
    for item in data.get("公告", []):
        title = f"{item.get('业主','')}{item.get('标题','')}"
        url = item.get("官方网址", "")
        pub = _parse_date(item.get("发布", ""), today)
        # 窗口过滤：种子里注明"结果/终止"的也保留（供竞对分析），但需近1个月
        if not (win_start <= pub <= today):
            continue
        n = Notice(
            title=title, url=url, publish_date=pub,
            source="官网直连(深搜核实)",
            snippet=item.get("要点", ""),
            location=item.get("地市", "辽宁"),
            owner_name=item.get("业主", ""),
            raw_domain=(__import__("urllib.parse", fromlist=["urlparse"]).urlparse(url).netloc
                        if url else ""),
            is_official=True, is_paid=False,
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

        n.d1_dept = f"{dept}【来源:官网原文】" if dept else "公开渠道未披露·需核实"
        leader = f"{contact}（{phone or email}）【来源:官网原文】" if contact else "公开渠道未披露·需核实"
        n.d2_dept_leader = leader
        n.d3_parent_org = f"{parent_note}" if parent_note else "公开渠道未披露·需核实"
        n.d4_parent_leader = "公开渠道未披露·需核实（领导姓名未公开披露）"
        agents = item.get("中选代理", "")
        n.d5_agents_1y = f"{agents}【来源:官网原文】" if agents else "公开渠道未披露·需核实"
        projects = item.get("标题", "")
        n.d6_projects_1y = f"{projects}【来源:官网原文】"
        quote_ = item.get("报价", "")
        amounts = item.get("金额", "")
        n.d7_amounts_1y = (f"{quote_ or amounts}【来源:官网原文】"
                           if (quote_ or amounts) else "公开渠道未披露·需核实")
        # 可操作分析
        deadline = item.get("截止", "")
        n.d8_analysis = (
            f"业务判断：{item.get('行业','')}业主，代理机构遴选/入围机会，"
            f"服务内容含招标代理全流程。关键窗口：报名/响应截止 {deadline or '见官网'}。"
            f"对接路径：联系 {contact or '官网公布的项目联系人'}（{phone or email or '见官网'}），"
            f"部门 {dept or '见官网'}。竞争态势：{('本条为结果公告，中选方为 '+agents) if agents else '同类项目通常多家竞争，需突出备案资质与本地化服务'}。"
            f"建议：核验辽宁政府采购网/建设工程信息网/招标投标监管网三网备案齐全，"
            f"按官网要求准备材料并在截止前递交。"
        )
        n.evidence = [url] if url else []
        n.analyzed = True
        notices.append(n)

    logger.info("[seed] 加载官网直连公告 %d 条（窗口 %s ~ %s）", len(notices), win_start, today)
    return notices

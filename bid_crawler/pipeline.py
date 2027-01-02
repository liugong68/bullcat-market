"""全口径主流程：分层矩阵检索 + 官方平台/业主官网直连 + 聚合回溯 +
归一化去重 + 官网一手事实 + 情报字段/尽调八项 + 结构化 HTML 简报。
"""

from __future__ import annotations

import json
import logging
from datetime import date

from . import config, report, seed
from .dedup import load_seen, save_seen
from .models import Notice
from .sources import multi_engine, portals

logger = logging.getLogger(__name__)


def _notice_from_dict(x: dict) -> Notice:
    sq = x.get("source_quality", {})
    dd = x.get("尽调", {})
    cl = x.get("classification", {})
    intel = x.get("情报字段", {})
    return Notice(
        title=x["title"], url=x["url"],
        publish_date=date.fromisoformat(x["publish_date"]),
        source=x.get("source", ""), snippet=x.get("snippet", ""),
        location=x.get("location", ""), owner_name=x.get("owner_name", ""),
        category=cl.get("category", "未分类"),
        owner_type=cl.get("owner_type", "待核实"),
        status=cl.get("status", "新增"),
        is_core=cl.get("is_core", True),
        coverage_dims=cl.get("coverage_dims", []),
        select_method=intel.get("遴选方式", ""),
        service_period=intel.get("服务期", ""),
        incumbent_agents=intel.get("上期或入围代理机构", ""),
        dept_contact=intel.get("经办部门与联系人", ""),
        key_dates=intel.get("报名或开标时间", ""),
        qualification=intel.get("关键资格门槛", ""),
        entry_point=intel.get("切入要点", ""),
        raw_domain=sq.get("domain", ""),
        is_paid=sq.get("is_paid_aggregator", False),
        is_official=sq.get("is_official", False),
        official_backtrack=sq.get("official_backtrack", ""),
        needs_official_recheck=sq.get("needs_official_recheck", False),
        d1_dept=dd.get("1_负责部门", ""),
        d2_dept_leader=dd.get("2_部门领导", ""),
        d3_parent_org=dd.get("3_上级单位", ""),
        d4_parent_leader=dd.get("4_上级主管领导", ""),
        d5_agents_1y=dd.get("5_近一年代理公司", ""),
        d6_projects_1y=dd.get("6_近一年招标项目", ""),
        d7_amounts_1y=dd.get("7_中标金额", ""),
        d8_analysis=dd.get("8_分析数据", ""),
        evidence=dd.get("来源链接", []),
        analyzed=x.get("analyzed", False),
    )


def _load_day_history(today: date) -> list[Notice]:
    p = config.HISTORY_DIR / f"{today.isoformat()}.json"
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("[pipeline] 读取当日存档失败 %s: %s", p, exc)
        return []
    return [_notice_from_dict(x) for x in data.get("notices", [])]


def _merge_notices(groups: list[list[Notice]]) -> list[Notice]:
    """合并多来源结果：官方源优先，合并覆盖维度，按归一化键去重。"""
    merged: dict[str, Notice] = {}
    for group in groups:
        for n in group:
            key = n.uid
            if not key:
                continue
            cur = merged.get(key)
            if cur is None:
                merged[key] = n
                continue
            cur.coverage_dims = list(dict.fromkeys(cur.coverage_dims + n.coverage_dims))
            cur.evidence = list(dict.fromkeys(cur.evidence + n.evidence))
            n_better = (
                (n.is_official and not cur.is_official)
                or (n.is_official == cur.is_official and bool(n.primary_url) and not cur.primary_url)
                or (n.is_official == cur.is_official and n.analyzed and not cur.analyzed)
                or (n.is_official == cur.is_official and n.publish_date > cur.publish_date)
            )
            if n_better:
                dims, ev = cur.coverage_dims, cur.evidence
                merged[key] = n
                merged[key].coverage_dims = list(dict.fromkeys(dims + n.coverage_dims))
                merged[key].evidence = list(dict.fromkeys(ev + n.evidence))
    return list(merged.values())


def run_pipeline(today: date | None = None, analyze: bool = True,
                 analyze_limit: int = 20, max_queries: int = 120,
                 lookback: int | None = None,
                 probe_portals: bool = True,
                 backtrack: bool = True) -> dict:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = today or date.today()
    win_start, win_end = config.window_dates(today, lookback)
    specs = config.build_query_specs(max_queries)
    coverage = config.coverage_summary(specs)
    source_names = ["官网直连(深搜核实)", "全口径多引擎", "官方平台与业主官网直连"]

    # 1) 官网直连种子库（全网深搜核实过的官方源，质量最高，作为骨架）
    seed_notices = seed.load_seed_notices(today, lookback=lookback)

    # 2) 全口径分层矩阵检索（L1~L9）
    try:
        crawled = multi_engine.fetch(win_start, win_end, specs=specs)
    except Exception as exc:
        logger.error("[pipeline] 多引擎检索失败: %s", exc)
        crawled = []

    # 3) 官方交易平台 + 业主官网直连（有效连接检查 + 列表抓取）
    portal_notices: list[Notice] = []
    portal_report: list[dict] = []
    if probe_portals:
        try:
            portal_notices, portal_report = portals.fetch_portal_notices(win_start, win_end)
        except Exception as exc:
            logger.error("[pipeline] 平台直连失败: %s", exc)

    # 4) 合并归一化去重 + 质量闸门
    merged = multi_engine.dedup_and_filter(
        _merge_notices([seed_notices, crawled, portal_notices]), win_start, win_end
    )
    logger.info("[pipeline] 种子 %d + 检索 %d + 直连 %d → 合并去重 %d 条",
                len(seed_notices), len(crawled), len(portal_notices), len(merged))

    # 5) 聚合源线索回溯官方源
    if backtrack:
        try:
            bt = portals.backtrack_leads(merged, win_start, win_end)
            logger.info("[pipeline] 聚合线索回溯官方源成功 %d 条", bt)
        except Exception as exc:
            logger.error("[pipeline] 回溯失败: %s", exc)

    # 6) 跨天去重（seen.json；同日重跑由 day_existing 兜底）
    seen = load_seen()
    fresh = [n for n in merged if n.uid not in seen]
    all_uids = {n.uid for n in merged}
    logger.info("[pipeline] 跨天去重后新增 %d 条", len(fresh))

    # 7) 情报字段抽取 + 招标人尽调八项 + 文星适配度
    if analyze:
        need = [n for n in merged if not n.analyzed][:analyze_limit]
        if need:
            from .analyzer import ANALYSIS_MODEL, analyze_all
            client = None
            try:
                client = TokenHubClient(model=ANALYSIS_MODEL)
            except Exception as exc:
                logger.warning("[pipeline] 分析模型不可用，降级为规则抽取尽调: %s", exc)
            analyze_all(need, client, today=today)

    # 8) 同日重跑合并，防止覆盖已有条目
    day_existing = _load_day_history(today)
    day_notices = list(merged)
    day_uids = {n.uid for n in day_notices}
    for n in day_existing:
        if n.uid not in day_uids and win_start <= n.publish_date <= today:
            day_uids.add(n.uid)
            day_notices.append(n)
    day_notices.sort(key=lambda x: (
        not x.is_official, x.is_paid, x.status != "新增", not x.is_core,
        -x.publish_date.toordinal(),
    ))

    # 9) 生成简报并存档
    html_str = report.build_report(day_notices, today, source_names,
                                   win_start, win_end, coverage, portal_report)
    out_path = report.save_report(html_str, today)
    save_seen(seen | all_uids)

    summary = {
        "date": today.isoformat(),
        "window": [win_start.isoformat(), win_end.isoformat()],
        "total": len(day_notices),
        "fresh": len(fresh),
        "core_new": sum(1 for n in day_notices if n.status == "新增" and n.is_core),
        "status_changes": sum(1 for n in day_notices if n.status != "新增"),
        "official_sources": sum(1 for n in day_notices if n.is_official),
        "paid_aggregators": sum(1 for n in day_notices if n.is_paid or n.needs_official_recheck),
        "analyzed": sum(1 for n in day_notices if n.analyzed),
        "coverage": coverage,
        "portal_connectivity": portal_report,
        "sources": source_names,
        "report_path": out_path,
        "notices": [n.to_dict() for n in day_notices],
    }
    (config.HISTORY_DIR / f"{today.isoformat()}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("[pipeline] 完成：窗口内全量 %d，本次新增 %d，简报 %s",
                len(day_notices), len(fresh), out_path)
    return summary

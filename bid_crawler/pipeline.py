"""主流程：多引擎检索 -> 收费站过滤/官方源回溯 -> 归一化去重 ->
官网连接抓取一手事实 -> 招标人尽调八项 -> 生成可操作简报。"""

import json
import logging
from datetime import date

from tokenhub import TokenHubClient

from . import config, report, seed
from .models import Notice
from .sources import SOURCES
from .dedup import load_seen, save_seen

logger = logging.getLogger(__name__)


def _load_day_history(today: date) -> list[Notice]:
    """读取当日已存档的机会，用于同日重跑时合并，防止简报/history 被增量覆盖。"""
    p = config.HISTORY_DIR / f"{today.isoformat()}.json"
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("[pipeline] 读取当日存档失败 %s: %s", p, exc)
        return []
    out: list[Notice] = []
    for x in data.get("notices", []):
        sq = x.get("source_quality", {})
        dd = x.get("尽调", {})
        out.append(Notice(
            title=x["title"], url=x["url"],
            publish_date=date.fromisoformat(x["publish_date"]),
            source=x.get("source", ""), snippet=x.get("snippet", ""),
            location=x.get("location", ""), owner_name=x.get("owner_name", ""),
            raw_domain=sq.get("domain", ""),
            is_paid=sq.get("is_paid_aggregator", False),
            is_official=sq.get("is_official", False),
            official_backtrack=sq.get("official_backtrack", ""),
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
        ))
    return out


def run_pipeline(today: date | None = None, analyze: bool = True,
                 analyze_limit: int = 20, max_queries: int = 60) -> dict:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = today or date.today()
    win_start, win_end = config.window_dates(today)

    # 1) 官网直连种子库（全网深搜核实过的官方源，质量最高，作为骨架）
    seed_notices = seed.load_seed_notices(today)
    source_names = []
    for _sn in ("官网直连(深搜核实)", "收费聚合站·请人工核实"):
        if any(n.source == _sn for n in seed_notices):
            source_names.append(_sn)

    # 2) 全口径多引擎检索（增量发现；内部已做收费站过滤/归一化去重）
    crawled: list[Notice] = []
    for src in SOURCES:
        if src.__name__ not in source_names:
            source_names.append(getattr(src, "NAME", src.__name__))
        try:
            crawled.extend(src.fetch(win_start, win_end, max_queries=max_queries))
        except Exception as exc:
            logger.error("[pipeline] 数据源 %s 失败: %s", src.__name__, exc)

    # 3) 合并去重：种子库优先，脚本结果按归一化键剔除与种子/彼此重复者
    merged = list(seed_notices)
    seen_keys = {n.uid for n in merged}
    for n in crawled:
        if n.uid in seen_keys:
            continue
        seen_keys.add(n.uid)
        merged.append(n)
    logger.info("[pipeline] 种子 %d + 检索 %d → 合并去重 %d 条",
                len(seed_notices), len(crawled), len(merged))

    # 4) 跨天去重（seen.json）
    seen = load_seen()
    fresh = [n for n in merged if n.uid not in seen]
    all_uids = {n.uid for n in merged}
    logger.info("[pipeline] 跨天去重后新增 %d 条", len(fresh))

    # 5) 官网连接 + 尽调八项：种子已完成尽调，脚本发现且未分析的也一并尽调（全量口径）
    if analyze:
        need = [n for n in merged if not n.analyzed][:analyze_limit]
        if need:
            from .analyzer import ANALYSIS_MODEL, analyze_all
            client = TokenHubClient(model=ANALYSIS_MODEL)
            analyze_all(need, client)

    # 4b) 同日重跑合并：把当日 history 中已有、但本轮窗口外/被过滤的条目补回，防止丢失
    day_existing = _load_day_history(today)
    day_notices = list(merged)
    day_uids = {n.uid for n in day_notices}
    for n in day_existing:
        if n.uid not in day_uids and win_start <= n.publish_date <= today:
            day_uids.add(n.uid)
            day_notices.append(n)
    logger.info("[pipeline] 简报输出 %d 条（窗口内全量 %d + 当日已存补充 %d）",
                len(day_notices), len(merged), len(day_notices) - len(merged))

    official_cnt = sum(1 for n in day_notices if n.is_official)
    paid_cnt = sum(1 for n in day_notices if n.is_paid)

    # 4) 生成简报（窗口内全量机会，不删减）
    html_str = report.build_report(day_notices, today, source_names, win_start, win_end)
    out_path = report.save_report(html_str, today)

    # 5) 存档
    save_seen(seen | all_uids)
    summary = {
        "date": today.isoformat(),
        "window": [win_start.isoformat(), win_end.isoformat()],
        "total": len(day_notices), "fresh": len(fresh),
        "fresh_this_run": len(fresh),
        "official_sources": official_cnt, "paid_aggregators": paid_cnt,
        "analyzed": sum(1 for n in day_notices if n.analyzed),
        "sources": source_names, "report_path": out_path,
        "notices": [n.to_dict() for n in day_notices],
    }
    (config.HISTORY_DIR / f"{today.isoformat()}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("[pipeline] 完成：窗口内全量 %d，本次新增 %d，简报 %s",
                len(day_notices), len(fresh), out_path)
    return summary

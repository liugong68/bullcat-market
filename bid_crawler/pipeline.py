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

    # 5) 官网连接 + 尽调八项：种子已完成尽调，仅对脚本发现且未分析的做尽调
    if analyze:
        need = [n for n in fresh if not n.analyzed][:analyze_limit]
        if need:
            from .analyzer import ANALYSIS_MODEL, analyze_all
            client = TokenHubClient(model=ANALYSIS_MODEL)
            analyze_all(need, client)

    official_cnt = sum(1 for n in fresh if n.is_official)
    paid_cnt = sum(1 for n in fresh if n.is_paid)

    # 4) 生成简报
    html_str = report.build_report(fresh, today, source_names, win_start, win_end)
    out_path = report.save_report(html_str, today)

    # 5) 存档
    save_seen(seen | all_uids)
    summary = {
        "date": today.isoformat(),
        "window": [win_start.isoformat(), win_end.isoformat()],
        "total": len(merged), "fresh": len(fresh),
        "official_sources": official_cnt, "paid_aggregators": paid_cnt,
        "analyzed": sum(1 for n in fresh if n.analyzed),
        "sources": source_names, "report_path": out_path,
        "notices": [n.to_dict() for n in fresh],
    }
    (config.HISTORY_DIR / f"{today.isoformat()}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("[pipeline] 完成：合并 %d，新增 %d，简报 %s", len(merged), len(fresh), out_path)
    return summary

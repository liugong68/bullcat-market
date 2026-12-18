"""主流程：全网检索代理机构遴选机会 -> 去重 -> 招标人尽调八项 -> 生成简报。"""

import json
import logging
from datetime import date

from tokenhub import TokenHubClient

from . import config, report
from .models import Notice
from .sources import SOURCES
from .dedup import load_seen, save_seen

logger = logging.getLogger(__name__)


def run_pipeline(today: date | None = None, analyze: bool = True,
                 analyze_limit: int = 20, max_queries: int = 40) -> dict:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = today or date.today()
    win_start, win_end = config.window_dates(today)

    # 1) 全网检索
    all_notices: list[Notice] = []
    source_names: list[str] = []
    for src in SOURCES:
        source_names.append(getattr(src, "NAME", src.__name__))
        try:
            if getattr(src, "NAME", "") == "全网检索(360)":
                all_notices.extend(src.fetch(win_start, win_end, max_queries=max_queries))
            else:
                all_notices.extend(src.fetch(win_start, win_end))
        except Exception as exc:
            logger.error("[pipeline] 数据源 %s 失败: %s", src.__name__, exc)

    # 2) 去重（标题 uid + seen.json）
    seen = load_seen()
    fresh = [n for n in all_notices if n.uid not in seen]
    all_uids = {n.uid for n in all_notices}
    logger.info("[pipeline] 检索 %d 条，去重后新增 %d 条", len(all_notices), len(fresh))

    # 3) 招标人尽调八项
    if analyze and fresh:
        from .analyzer import ANALYSIS_MODEL, analyze_all
        client = TokenHubClient(model=ANALYSIS_MODEL)
        analyze_all(fresh[:analyze_limit], client)

    # 4) 生成简报
    html_str = report.build_report(fresh, today, source_names, win_start, win_end)
    out_path = report.save_report(html_str, today)

    # 5) 存档
    save_seen(seen | all_uids)
    summary = {
        "date": today.isoformat(),
        "window": [win_start.isoformat(), win_end.isoformat()],
        "total": len(all_notices), "fresh": len(fresh),
        "analyzed": sum(1 for n in fresh if n.analyzed),
        "sources": source_names, "report_path": out_path,
        "notices": [n.to_dict() for n in fresh],
    }
    (config.HISTORY_DIR / f"{today.isoformat()}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("[pipeline] 完成：检索 %d，新增 %d，简报 %s", len(all_notices), len(fresh), out_path)
    return summary

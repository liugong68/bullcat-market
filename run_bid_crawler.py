#!/usr/bin/env python3
"""辽宁「遴选招标代理机构」全口径情报命令行入口。

用法：
    python run_bid_crawler.py                       # 全口径检索 + 尽调 + 简报
    python run_bid_crawler.py --coverage-only       # 仅输出检索矩阵覆盖度自检
    python run_bid_crawler.py --no-analyze          # 只检索不分析（不耗 token）
    python run_bid_crawler.py --queries 200         # 扩大检索矩阵（默认120，上限为全量矩阵）
    python run_bid_crawler.py --lookback 7          # 检索窗口天数（默认7）
    python run_bid_crawler.py --date 2027-01-02     # 指定基准日期

邮件推送由 WorkBuddy 自动化任务运行本脚本后，用 Agent Mail 发送 HTML 简报。
"""

import argparse
import json
import sys
from datetime import datetime

from bid_crawler import config, run_pipeline

DEFAULT_EMAIL = "3290841@qq.com"


def main():
    ap = argparse.ArgumentParser(description="辽宁招标代理机构遴选全口径情报")
    ap.add_argument("--no-analyze", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--queries", type=int, default=120)
    ap.add_argument("--lookback", type=int, default=config.LOOKBACK_DAYS)
    ap.add_argument("--date", help="基准日期 YYYY-MM-DD")
    ap.add_argument("--no-portals", action="store_true", help="跳过官方平台/业主官网直连探测")
    ap.add_argument("--no-backtrack", action="store_true", help="跳过聚合源回溯官方源")
    ap.add_argument("--coverage-only", action="store_true", help="仅输出检索矩阵覆盖度自检")
    args = ap.parse_args()

    queries = config.effective_queries(args.queries)
    limit = config.effective_analyze_limit(args.limit)

    if args.coverage_only:
        print(json.dumps(config.coverage_summary(config.build_query_specs(queries)),
                         ensure_ascii=False, indent=2))
        return

    today = None
    if args.date:
        try:
            today = datetime.strptime(args.date, "%Y-%m-%d").date()
        except ValueError:
            print("日期格式错误", file=sys.stderr)
            sys.exit(1)

    result = run_pipeline(
        today=today, analyze=not args.no_analyze,
        analyze_limit=limit, max_queries=queries,
        lookback=args.lookback,
        probe_portals=not args.no_portals,
        backtrack=not args.no_backtrack,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

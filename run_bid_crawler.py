#!/usr/bin/env python3
"""招标代理业务机会情报命令行入口。

用法：
    python run_bid_crawler.py                    # 全网检索 + 尽调(前20条) + 简报
    python run_bid_crawler.py --no-analyze        # 只检索不分析
    python run_bid_crawler.py --limit 30          # 尽调条数
    python run_bid_crawler.py --queries 60        # 检索 query 数（越大覆盖越广）

邮件推送由 WorkBuddy 自动化任务运行本脚本后，用 Agent Mail 发送 HTML 简报。
"""

import argparse
import json
import sys
from datetime import date, datetime

from bid_crawler import run_pipeline

DEFAULT_EMAIL = "3290841@qq.com"


def main():
    ap = argparse.ArgumentParser(description="辽宁招标代理业务机会情报")
    ap.add_argument("--no-analyze", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--queries", type=int, default=40)
    ap.add_argument("--date", help="基准日期 YYYY-MM-DD")
    args = ap.parse_args()

    today = None
    if args.date:
        try:
            today = datetime.strptime(args.date, "%Y-%m-%d").date()
        except ValueError:
            print("日期格式错误", file=sys.stderr)
            sys.exit(1)

    result = run_pipeline(today=today, analyze=not args.no_analyze,
                          analyze_limit=args.limit, max_queries=args.queries)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""去重模块：基于本地 seen.json 存档，过滤已处理过的公告。

设计：
- 每条公告的 uid = 来源::URL，稳定不变；
- 首次运行 seen.json 不存在时，从现有历史简报文本中提取 URL 作为初始基线，
  避免与过往推送重复；
- 每次成功生成简报后，将本次全部 uid 写回 seen.json。
"""

import json
import logging
import re
from pathlib import Path

from . import config
from .models import Notice

logger = logging.getLogger(__name__)


def load_seen() -> set[str]:
    """读取已处理 uid 集合。文件不存在则返回空集合。"""
    p = config.SEEN_PATH
    if not p.exists():
        return set()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return set(str(x) for x in data)
    except Exception as exc:
        logger.warning("[dedup] 读取 seen.json 失败，按空集合处理: %s", exc)
    return set()


def save_seen(uids: set[str]) -> None:
    """将 uid 集合写回存档。"""
    config.SEEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.SEEN_PATH.write_text(
        json.dumps(sorted(uids), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def seed_from_history(history_files: list[Path]) -> set[str]:
    """从历史简报 HTML/MD 中提取公告 URL，作为初始去重基线。

    uid 中的 URL 部分用于匹配（来源名可能不完全一致），
    这里返回 URL 字符串集合，供 filter_notices 做宽松匹配。
    """
    urls: set[str] = set()
    pattern = re.compile(r"https?://[^\s\"'<>]+?\.html")
    for f in history_files:
        if not f.exists():
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for u in pattern.findall(text):
            urls.add(u.strip())
    return urls


def filter_notices(
    notices: list[Notice],
    seen: set[str],
    history_urls: set[str] | None = None,
) -> tuple[list[Notice], set[str]]:
    """过滤已处理公告，返回 (新增列表, 本次全部 uid)。

    history_urls 存在时，额外按 URL 前缀匹配历史基线（宽松去重）。
    """
    history_urls = history_urls or set()
    fresh: list[Notice] = []
    all_uids: set[str] = set()

    for n in notices:
        all_uids.add(n.uid)
        if n.uid in seen:
            continue
        # 宽松历史匹配：URL 完全一致，或历史 URL 以本条 URL 结尾
        if any(n.url == h or h.endswith(n.url) or n.url.endswith(h)
               for h in history_urls if h):
            continue
        fresh.append(n)

    logger.info("[dedup] 抓取 %d 条，去重后新增 %d 条", len(notices), len(fresh))
    return fresh, all_uids

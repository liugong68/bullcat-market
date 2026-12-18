"""全网发现入口：通过 360 搜索检索"遴选招标代理机构"类公告。

实测（2026-12-18）：
- 360 搜索 so.com 稳定返回 15 条/页真实结果，能命中辽宁招标网、千里马、
  采招网、各地政府/高校/医院官网发布的代理机构遴选/入围/入库公告。
- 百度有验证码、必应中文招标检索质量差、中国政府采购网有反爬，故以 360 为主。
- 360 结果链接为 JS 跳转，无法直接解析真实 URL；保留标题+来源域名+摘要，
  并以标题作为去重键。真实链接可由标题在简报中点击检索回溯。

多关键词矩阵覆盖：地域(14地市) × 遴选动作 × 业主类型，全口径（政府+企业）。
"""

import re
import time
import logging
from datetime import date, datetime
from urllib.parse import quote, urlparse

import requests
from bs4 import BeautifulSoup

from .. import config
from ..models import Notice

logger = logging.getLogger(__name__)

NAME = "全网检索(360)"
RE_DATE = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})")


def _extract_date(text: str, today: date) -> date:
    """从摘要中提取近7天内的日期；否则按今天。

    搜索摘要里的日期常是历史项目日期，若早于窗口则忽略，避免误过滤。
    """
    m = RE_DATE.search(text)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            # 只接受近30天内的日期，否则视为无关历史日期
            if 0 <= (today - d).days <= 30:
                return d
        except ValueError:
            pass
    return today


def _source_domain(href: str) -> str:
    try:
        host = href.split("//")[-1].split("/")[0].replace("www.", "")
        return host[:40]
    except Exception:
        return ""


def _parse_results(html: str, today: date) -> list[Notice]:
    """解析 360 搜索结果页。"""
    soup = BeautifulSoup(html, "html.parser")
    results: list[Notice] = []
    for h3 in soup.select("h3"):
        a = h3.find("a", href=True)
        title = h3.get_text(" ", strip=True)
        if not a or not title:
            continue
        href = a["href"]
        # 摘要：结果块父容器内的正文
        block = h3.find_parent("li") or h3.parent.parent
        snippet = ""
        if block:
            p = block.find(["p", "div"], class_=lambda c: c and ("res-desc" in c or "res-linkinfo" in c or "desc" in c))
            snippet = p.get_text(" ", strip=True)[:220] if p else block.get_text(" ", strip=True)[:220]

        if not config.is_target_notice(title):
            continue

        pub = _extract_date(snippet + " " + title, today)
        results.append(Notice(
            title=title,
            url=href if href.startswith("http") else ("https:" + href if href.startswith("//") else href),
            publish_date=pub,
            source=NAME,
            snippet=snippet,
            location=_guess_location(title),
            owner_name=_guess_owner(title),
        ))
    return results


def _guess_location(title: str) -> str:
    for r in config.REGION_TERMS:
        if r in title:
            return r
    return "辽宁"


def _guess_owner(title: str) -> str:
    """从标题粗提业主单位名（供后续尽调阶段确认）。"""
    # 取"关于"后到"招标代理/采购代理/遴选"前的片段
    m = re.search(r"关于(.{2,40}?)(?:招标代理|采购代理|代理机构|遴选|入围)", title)
    if m:
        return m.group(1).strip()
    return ""


def fetch(win_start: date, win_end: date, max_queries: int = 40) -> list[Notice]:
    """按关键词矩阵全网检索，聚合去重后返回目标公告。"""
    queries = config.build_queries(max_queries)
    all_notices: list[Notice] = []
    today = win_end
    sess = __import__("requests").Session()

    for i, q in enumerate(queries, 1):
        url = config.SOGOU_BASE + quote(q)
        try:
            resp = sess.get(url, headers=config.HEADERS, timeout=config.REQUEST_TIMEOUT)
            if resp.status_code != 200:
                logger.warning("[search] q=%s status=%s", q, resp.status_code)
                continue
            found = _parse_results(resp.text, today)
            all_notices.extend(found)
            logger.info("[search] %d/%d q=%s -> %d 条命中", i, len(queries), q, len(found))
        except Exception as exc:
            logger.error("[search] q=%s 失败: %s", q, exc)
        time.sleep(config.REQUEST_DELAY)

    # 按标题去重，保留最新日期
    dedup: dict[str, Notice] = {}
    for n in all_notices:
        key = n.title
        if key not in dedup or n.publish_date > dedup[key].publish_date:
            dedup[key] = n

    # 时间窗过滤
    final = [n for n in dedup.values() if win_start <= n.publish_date <= win_end]
    logger.info("[search] 检索完成：%d queries，去重后 %d 条，窗口内 %d 条",
                len(queries), len(dedup), len(final))
    return final

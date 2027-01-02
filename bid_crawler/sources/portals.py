"""官方交易平台 / 业主官网直连与聚合线索回溯。

对应检索矩阵 L3(官方交易平台) / L4(业主官网) / L5(聚合补漏回溯)：
1. 对辽宁省公共资源交易中心、14 地市分中心、中国政府采购网及辽宁分网、
   省招标投标监管网、全国平台，以及邮政/人保/中烟/国网/交投/高校采购网等
   业主官网做有效连接探测与公告列表抓取；
2. 垂直/聚合平台仅作线索发现，命中后必须回溯官方源核验，未回溯成功的一律
   标注「以官方源复核」；
3. 输出连通性报告，供简报「检索覆盖的维度与来源清单」使用。
"""

from __future__ import annotations

import logging
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .. import config
from ..models import Notice
from . import multi_engine

logger = logging.getLogger(__name__)

NAME = "官方平台与业主官网直连"
RE_DATE = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})")


def _headers() -> dict:
    h = dict(config.HEADERS)
    h["User-Agent"] = random.choice(config.UA_POOL)
    return h


def probe_portal(portal: dict, timeout: int = 12) -> dict:
    """对单个平台/官网做有效连接探测。"""
    url = portal.get("url", "")
    name = portal.get("name", portal.get("domain", ""))
    rec = {
        "name": name, "domain": portal.get("domain", ""), "url": url,
        "category": portal.get("category", ""),
        "ok": False, "status": 0, "elapsed": 0.0, "note": "",
    }
    if not url:
        rec["note"] = "未提供统一入口（按业主官网群逐站检索）"
        return rec
    t0 = time.monotonic()
    try:
        r = requests.get(url, headers=_headers(), timeout=timeout, allow_redirects=True)
        rec["status"] = r.status_code
        rec["ok"] = r.status_code == 200 and len(r.content) > 500
        rec["elapsed"] = round(time.monotonic() - t0, 2)
        rec["note"] = "可连接" if rec["ok"] else f"HTTP {r.status_code}"
    except Exception as exc:
        rec["elapsed"] = round(time.monotonic() - t0, 2)
        rec["note"] = f"连接失败: {type(exc).__name__}"
        logger.debug("[portals] %s 连接失败: %s", name, exc)
    return rec


def _extract_window_date(text: str, win_start: date, win_end: date) -> tuple[date, bool]:
    for m in RE_DATE.finditer(text or ""):
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if win_start <= d <= win_end:
            return d, True
    return win_end, False


def _parse_listing(html: bytes, base_url: str, portal: dict,
                   win_start: date, win_end: date) -> list[Notice]:
    """从平台首页/公告列表页解析与代理遴选相关的链接。"""
    soup = BeautifulSoup(html, "html.parser")
    out: list[Notice] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        title = a.get_text(" ", strip=True)
        if len(title) < 8 or not config.is_target_notice(title):
            continue
        link = urljoin(base_url, a["href"])
        if not link.startswith("http") or link in seen:
            continue
        seen.add(link)
        block = a.find_parent("li") or a.find_parent("tr") or a.parent
        snippet = block.get_text(" ", strip=True)[:260] if block else title
        pub_date, verified = _extract_window_date(snippet + " " + title, win_start, win_end)
        cls = config.classify_notice(title, snippet, link)
        out.append(Notice(
            title=title, url=link, publish_date=pub_date,
            source=f"直连·{portal['name']}", snippet=snippet,
            location=cls["location"], owner_name=multi_engine._guess_owner(title),
            category=cls["category"], owner_type=cls["owner_type"],
            status=cls["status"], is_core=cls["is_core"],
            coverage_dims=[f"L3-官方平台" if portal["category"] == "官方交易平台" else "L4-业主官网",
                           portal["name"]],
            raw_domain=urlparse(link).netloc.replace("www.", ""),
            is_official=config.is_official_source(link),
            is_paid=config.is_paid_aggregator(link),
            date_verified=verified,
            needs_official_recheck=config.is_paid_aggregator(link),
        ))
    return out


def fetch_portal_notices(win_start: date, win_end: date,
                         timeout: int = 8,
                         include_owner_portals: bool = True) -> tuple[list[Notice], list[dict]]:
    """直连各官方交易平台与业主官网，返回 (公告列表, 连通性报告)；并发执行保证云端时效。"""
    portals: list[dict] = []
    for cat in ("官方交易平台", "业主官网"):
        if cat == "业主官网" and not include_owner_portals:
            continue
        for p in config.PLATFORMS[cat]:
            portals.append({**p, "category": cat})

    def _one(portal):
        rec = probe_portal(portal, timeout=timeout)
        rec["category"] = portal["category"]
        found = []
        if rec["ok"]:
            try:
                r = requests.get(rec["url"], headers=_headers(), timeout=timeout)
                found = _parse_listing(r.content, rec["url"], portal, win_start, win_end)
                rec["hits"] = len(found)
            except Exception as exc:
                rec["hits"] = 0
                logger.debug("[portals] %s 列表解析失败: %s", portal["name"], exc)
        return found, rec

    notices: list[Notice] = []
    report: list[dict] = []
    with ThreadPoolExecutor(max_workers=config.PORTAL_CONCURRENCY) as pool:
        for found, rec in pool.map(_one, portals):
            notices.extend(found)
            report.append(rec)
    return notices, report


def backtrack_leads(notices: list[Notice], win_start: date, win_end: date,
                    limit: int = config.BACKTRACK_LIMIT) -> int:
    """对聚合源线索回溯官方源；并发执行并控制上限，成功则改写 official_backtrack 并清除待复核标记。"""
    from . import official
    candidates = [n for n in notices if (n.is_paid or not n.is_official)][:limit]
    if not candidates:
        return 0

    def _one(n):
        return n, official.backtrack_official(n.title, n.owner_name)

    done = 0
    with ThreadPoolExecutor(max_workers=config.BACKTRACK_CONCURRENCY) as pool:
        for n, official_url in pool.map(_one, candidates):
            if official_url:
                n.official_backtrack = official_url
                n.is_official = True
                n.needs_official_recheck = False
                n.coverage_dims = list(dict.fromkeys(n.coverage_dims + ["官方源回溯成功"]))
                done += 1
            else:
                n.needs_official_recheck = True
    return done

"""全口径多引擎检索：360移动 / 必应 / 搜狗移动 / 百度移动。

按 config.FULL_MATRIX 的 L1~L9 分层轮询执行，覆盖：
地域(辽宁+14地市) × 五类业主 × 官方交易平台 × 业主官网 × 聚合补漏 ×
状态变更 × 逐日发布日期 × 叫法变体 × 政府采购/工程建设两大类。

能力：
1. 解析真实原发布 URL（还原搜索引擎跳转链），优先官方源；
2. 聚合站仅作线索并标注「以官方源复核」；
3. 按「业主+事项」归一化去重，合并命中维度；
4. 状态变更（结果/终止/废标/流标/二次）单独标注，不与新增机会混淆；
5. 发布日期须页面明文核实且落在窗口内，杜绝推测日期混入。
"""

from __future__ import annotations

import logging
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import parse_qs, quote, unquote, urlparse

import requests
from bs4 import BeautifulSoup

from .. import config
from ..models import Notice

logger = logging.getLogger(__name__)

NAME = "全口径多引擎"
RE_DATE = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})")
DATE_CONTEXT = re.compile(r"(发布|公告|日期|时间|2026|2027)")


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def _clean_jump(url: str) -> str:
    """将搜索引擎跳转链还原为真实URL。"""
    if not url:
        return ""
    url = unquote(url)
    if "so.com/jump" in url or "so.com/link" in url:
        qs = parse_qs(urlparse(url).query)
        real = qs.get("u") or qs.get("url") or []
        if real and real[0].startswith("http"):
            return real[0]
    return url if url.startswith("http") else ("https:" + url if url.startswith("//") else "")


def _extract_date(text: str, today: date, win_start: date) -> tuple[date, bool]:
    """返回 (发布日期, 是否明文核实)。多日期时优先取窗口内最接近今天的日期。"""
    candidates: list[date] = []
    for m in RE_DATE.finditer(text or ""):
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if win_start <= d <= today:
            ctx = text[max(0, m.start() - 12):m.end() + 12]
            score = 2 if DATE_CONTEXT.search(ctx) else 1
            candidates.append((score, d))
    if candidates:
        candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return candidates[0][1], True
    return today, False


def _make_notice(title: str, real_url: str, snippet: str, pub_date: date,
                 verified: bool, spec: config.QuerySpec | None = None,
                 engine: str = NAME) -> Notice:
    cls = config.classify_notice(title, snippet, real_url)
    dims = []
    if spec:
        dims = [spec.layer]
        for v in (spec.city, spec.owner_type, spec.platform, spec.status_dim,
                  spec.category, spec.date_hint):
            if v:
                dims.append(v)
    return Notice(
        title=title, url=real_url, publish_date=pub_date, source=engine,
        snippet=snippet[:260], location=cls["location"],
        owner_name=_guess_owner(title),
        category=cls["category"], owner_type=cls["owner_type"],
        status=cls["status"], is_core=cls["is_core"],
        coverage_dims=list(dict.fromkeys(dims)),
        raw_domain=_domain(real_url), date_verified=verified,
        is_official=config.is_official_source(real_url),
        is_paid=config.is_paid_aggregator(real_url),
        needs_official_recheck=config.is_paid_aggregator(real_url),
    )


def _parse_360(html: str, today: date, win_start: date,
               spec: config.QuerySpec | None) -> list[Notice]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for a in soup.select("a[data-url]"):
        h3 = a.find("h3") or (a.find(["h1", "h2"]) if a.name == "a" else None)
        title = (h3.get_text(" ", strip=True) if h3 else a.get_text(" ", strip=True))
        if not title or not config.is_target_notice(title):
            continue
        real = _clean_jump(a.get("data-url", ""))
        block = a.find_parent("li") or a.parent
        snippet = block.get_text(" ", strip=True)[:260] if block else ""
        pub_date, verified = _extract_date(snippet + " " + title, today, win_start)
        out.append(_make_notice(title, real, snippet, pub_date, verified, spec, NAME))
    return out


def _parse_bing(html: str, today: date, win_start: date,
                spec: config.QuerySpec | None) -> list[Notice]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for h2 in soup.select("h2"):
        a = h2.find("a", href=True)
        title = h2.get_text(" ", strip=True)
        if not a or not config.is_target_notice(title):
            continue
        real = _clean_jump(a["href"])
        li = h2.find_parent("li")
        snippet = li.get_text(" ", strip=True)[:260] if li else ""
        pub_date, verified = _extract_date(snippet + " " + title, today, win_start)
        out.append(_make_notice(title, real, snippet, pub_date, verified, spec, NAME))
    return out


def _parse_generic(html: str, today: date, win_start: date,
                   spec: config.QuerySpec | None, engine: str) -> list[Notice]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for h3 in soup.select("h3"):
        a = h3.find("a", href=True) or (h3 if h3.name == "a" else None)
        title = h3.get_text(" ", strip=True)
        if not title or not config.is_target_notice(title):
            continue
        real = _clean_jump(a.get("href", "")) if a else ""
        block = h3.find_parent("li") or h3.parent
        snippet = block.get_text(" ", strip=True)[:260] if block else ""
        pub_date, verified = _extract_date(snippet + " " + title, today, win_start)
        out.append(_make_notice(title, real, snippet, pub_date, verified, spec, engine))
    return out


def _guess_owner(title: str) -> str:
    m = re.search(r"关于(.{2,40}?)(?:招标代理|采购代理|代理机构|遴选|入围)", title)
    if m:
        return m.group(1).strip()
    m = re.match(r"([\u4e00-\u9fa5]{2,20}?(?:大学|学院|学校|医院|政府|局|中心|集团|公司|管理处|事务中心))", title)
    return m.group(1) if m else ""


def _parse(html: str, today: date, win_start: date,
           engine: str, spec: config.QuerySpec | None = None) -> list[Notice]:
    if engine == "360":
        return _parse_360(html, today, win_start, spec)
    if engine == "必应":
        return _parse_bing(html, today, win_start, spec)
    return _parse_generic(html, today, win_start, spec, engine)


def _is_blocked(html: str) -> bool:
    if len(html) < 6000:
        return True
    head = html[:800]
    return any(k in head for k in ["验证码", "安全验证", "访问异常", "请输入验证"])


def _headers_for(tmpl: str) -> dict:
    h = dict(config.HEADERS_MOBILE if ("so.com" in tmpl or "baidu" in tmpl or "sogou" in tmpl)
             else config.HEADERS)
    h["User-Agent"] = random.choice(config.UA_POOL)
    return h


def fetch_one(q: str, win_start: date, win_end: date,
              engine: str = "360", spec: config.QuerySpec | None = None,
              session: requests.Session | None = None) -> list[Notice]:
    """执行单条检索式（供矩阵与定向回溯复用）。"""
    tmpl = config.ENGINES.get(engine, config.ENGINES["360"])
    sess = session or requests.Session()
    url = tmpl.format(q=quote(q))
    try:
        resp = sess.get(url, headers=_headers_for(tmpl), timeout=config.REQUEST_TIMEOUT)
        if resp.status_code != 200 or _is_blocked(resp.text):
            logger.debug("[search] [%s] q=%s 被拦截/异常", engine, q[:24])
            return []
        return _parse(resp.text, win_end, win_start, engine, spec)
    except Exception as exc:
        logger.debug("[search] [%s] q=%s 失败: %s", engine, q[:24], exc)
        return []


def dedup_and_filter(notices: list[Notice], win_start: date, win_end: date) -> list[Notice]:
    """归一化去重（合并覆盖维度）+ 质量闸门（真实URL、明文日期、辽宁口径、时间窗）。"""
    dedup: dict[str, Notice] = {}
    for n in notices:
        key = n.uid
        if not key:
            continue
        cur = dedup.get(key)
        if cur is None:
            dedup[key] = n
            continue
        # 合并维度标签
        cur.coverage_dims = list(dict.fromkeys(cur.coverage_dims + n.coverage_dims))
        n_off = config.is_official_source(n.url)
        c_off = config.is_official_source(cur.url)
        if (n_off and not c_off) or (n_off == c_off and bool(n.url) and not cur.url) \
                or (n_off == c_off and n.publish_date > cur.publish_date):
            # 保留已合并的维度
            dims = cur.coverage_dims
            dedup[key] = n
            dedup[key].coverage_dims = list(dict.fromkeys(dims + n.coverage_dims))

    final = []
    for n in dedup.values():
        if not n.url or not n.date_verified:
            continue
        if not config.is_liaoning_notice(n.title, n.url, n.location):
            continue
        if not (win_start <= n.publish_date <= win_end):
            continue
        n.is_paid = config.is_paid_aggregator(n.url)
        n.is_official = config.is_official_source(n.url)
        n.needs_official_recheck = n.is_paid
        final.append(n)

    # 官方源优先、核心机会优先、状态变更置后、日期倒序
    final.sort(key=lambda x: (
        not x.is_official, x.is_paid,
        x.status != "新增", not x.is_core, -x.publish_date.toordinal(),
    ))
    return final


def fetch(win_start: date, win_end: date, max_queries: int = 120,
          specs: list[config.QuerySpec] | None = None) -> list[Notice]:
    """按全口径分层矩阵执行检索并返回去重后的 Notice 列表。"""
    specs = specs or config.build_query_specs(max_queries)
    all_notices: list[Notice] = []
    engine_items = list(config.ENGINES.items())
    tasks = [(i, spec, engine_items[(i - 1) % len(engine_items)][0])
             for i, spec in enumerate(specs, 1)]

    def _run(task):
        i, spec, engine = task
        sess = requests.Session()
        try:
            found = fetch_one(spec.q, win_start, win_end, engine, spec, sess)
            if found:
                logger.info("[search] %d/%d [%s|%s] q=%s -> %d 条",
                            i, len(specs), spec.layer, engine, spec.q[:34], len(found))
            return found
        finally:
            sess.close()
            time.sleep(config.REQUEST_DELAY + random.uniform(0, 0.4))

    with ThreadPoolExecutor(max_workers=config.CONCURRENCY) as pool:
        for found in pool.map(_run, tasks):
            all_notices.extend(found)

    final = dedup_and_filter(all_notices, win_start, win_end)
    logger.info("[search] 完成：%d queries × %d 引擎，原始 %d，窗口内去重后 %d，官方源 %d",
                len(specs), len(engine_items), len(all_notices), len(final),
                sum(1 for n in final if n.is_official))
    return final

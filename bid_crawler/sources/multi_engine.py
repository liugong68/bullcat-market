"""全口径多引擎检索：360移动 / 必应 / 搜狗移动 / 百度移动。

关键能力（用户最新要求）：
1. 解析每条结果的【真实原发布 URL】，而非搜索引擎跳转链。
   - 360移动：data-url 属性含 jump?u=<真实URL>
   - 必应：h2 > a[href] 直接是真实URL
   - 搜狗移动/百度移动：尽量解析，解析不到则保留搜索链接并在简报标注
2. 剔除收费聚合站（采招网/千里马/剑鱼/国信招投标等）。
3. 官方源回溯：若命中收费站，尝试在同一业主的其他结果中找官方源(gov/edu/ggzy)。
4. 按"业主+事项"归一化去重，解决转载重复。
5. 近1个月窗口（360用 adv_t=m 参数 + 本地日期过滤）。
"""

import re
import time
import random
import logging
from datetime import date
from urllib.parse import quote, unquote, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup

from .. import config
from ..models import Notice

logger = logging.getLogger(__name__)

NAME = "全口径多引擎"
RE_DATE = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})")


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
    # 360: https://m.so.com/jump?u=<real>&m=...  或  /link?url=...
    if "so.com/jump" in url or "so.com/link" in url:
        qs = parse_qs(urlparse(url).query)
        real = qs.get("u") or qs.get("url") or []
        if real and real[0].startswith("http"):
            return real[0]
    return url if url.startswith("http") else ("https:" + url if url.startswith("//") else "")


def _extract_date(text: str, today: date) -> tuple[date, bool]:
    """返回 (发布日期, 是否页面明文核实)。无明文日期不得默认当日混入近1个月简报。"""
    m = RE_DATE.search(text)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if 0 <= (today - d).days <= 30:
                return d, True
        except ValueError:
            pass
    return today, False


def _parse_360(html: str, today: date) -> list[Notice]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    # 360移动端：每个结果块的 a 带 data-url="...jump?u=<real>..."
    for a in soup.select("a[data-url]"):
        h3 = a.find("h3") or (a.find(["h1", "h2"]) if a.name == "a" else None)
        title = (h3.get_text(" ", strip=True) if h3 else a.get_text(" ", strip=True))
        if not title or not config.is_target_notice(title):
            continue
        real = _clean_jump(a.get("data-url", ""))
        block = a.find_parent("li") or a.parent
        snippet = block.get_text(" ", strip=True)[:240] if block else ""
        pub_date, verified = _extract_date(snippet + title, today)
        out.append(Notice(
            title=title, url=real, publish_date=pub_date,
            source=NAME, snippet=snippet, location=_guess_location(title),
            owner_name=_guess_owner(title), raw_domain=_domain(real),
            date_verified=verified,
        ))
    return out


def _parse_bing(html: str, today: date) -> list[Notice]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for h2 in soup.select("h2"):
        a = h2.find("a", href=True)
        title = h2.get_text(" ", strip=True)
        if not a or not config.is_target_notice(title):
            continue
        real = a["href"]
        li = h2.find_parent("li")
        snippet = li.get_text(" ", strip=True)[:240] if li else ""
        pub_date, verified = _extract_date(snippet + title, today)
        out.append(Notice(
            title=title, url=real, publish_date=pub_date,
            source=NAME, snippet=snippet, location=_guess_location(title),
            owner_name=_guess_owner(title), raw_domain=_domain(real),
            date_verified=verified,
        ))
    return out


def _parse_generic(html: str, today: date, engine: str) -> list[Notice]:
    """搜狗移动/百度移动兜底解析：取 h3/a 文本，URL尽力而为。"""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for h3 in soup.select("h3"):
        a = h3.find("a", href=True) or (h3 if h3.name == "a" else None)
        title = h3.get_text(" ", strip=True)
        if not title or not config.is_target_notice(title):
            continue
        real = _clean_jump(a.get("href", "")) if a else ""
        block = h3.find_parent("li") or h3.parent
        snippet = block.get_text(" ", strip=True)[:240] if block else ""
        pub_date, verified = _extract_date(snippet + title, today)
        out.append(Notice(
            title=title, url=real, publish_date=pub_date,
            source=NAME, snippet=snippet, location=_guess_location(title),
            owner_name=_guess_owner(title), raw_domain=_domain(real),
            date_verified=verified,
        ))
    return out


def _guess_location(title: str) -> str:
    for r in config.REGION_TERMS:
        if r in title:
            return r
    return "辽宁"


def _guess_owner(title: str) -> str:
    m = re.search(r"关于(.{2,40}?)(?:招标代理|采购代理|代理机构|遴选|入围)", title)
    if m:
        return m.group(1).strip()
    # 取"XX省/市/县 + 单位名"前缀
    m = re.match(r"([\u4e00-\u9fa5]{2,20}?(?:大学|学院|学校|医院|政府|局|中心|集团|公司|管理处|事务中心))", title)
    return m.group(1) if m else ""


def _parse(html: str, today: date, engine: str) -> list[Notice]:
    if engine == "360":
        return _parse_360(html, today)
    if engine == "必应":
        return _parse_bing(html, today)
    return _parse_generic(html, today, engine)


def _is_blocked(html: str) -> bool:
    """检测验证码/反爬拦截页。"""
    if len(html) < 6000:
        return True
    head = html[:800]
    return any(k in head for k in ["验证码", "安全验证", "访问异常", "请输入验证"])


def _headers_for(tmpl: str) -> dict:
    h = dict(config.HEADERS_MOBILE if ("so.com" in tmpl or "baidu" in tmpl or "sogou" in tmpl)
             else config.HEADERS)
    h["User-Agent"] = random.choice(config.UA_POOL)
    return h


def fetch(win_start: date, win_end: date, max_queries: int = 60) -> list[Notice]:
    queries = config.build_queries(max_queries)
    today = win_end
    all_notices: list[Notice] = []
    sess = requests.Session()

    for i, q in enumerate(queries, 1):
        # 每个 query 轮流用一个引擎，降低单引擎请求频率（反爬规避）
        engine_items = list(config.ENGINES.items())
        engine, tmpl = engine_items[(i - 1) % len(engine_items)]
        url = tmpl.format(q=quote(q))
        try:
            resp = sess.get(url, headers=_headers_for(tmpl), timeout=config.REQUEST_TIMEOUT)
            if resp.status_code != 200 or _is_blocked(resp.text):
                logger.debug("[search] [%s] q=%s 被拦截/异常，跳过", engine, q[:24])
                time.sleep(config.REQUEST_DELAY * 2)
                continue
            found = _parse(resp.text, today, engine)
            all_notices.extend(found)
            if found:
                logger.info("[search] %d/%d [%s] q=%s -> %d 条", i, len(queries), engine, q[:30], len(found))
        except Exception as exc:
            logger.debug("[search] [%s] q=%s 失败: %s", engine, q[:24], exc)
        time.sleep(config.REQUEST_DELAY + random.uniform(0, 0.6))

    # 1) 按归一化键去重：优先保留官方源、其次真实URL、再保留最新日期
    dedup: dict[str, Notice] = {}
    for n in all_notices:
        key = config.normalize_key(n.title)
        if not key:
            continue
        cur = dedup.get(key)
        if cur is None:
            dedup[key] = n
            continue
        n_off = config.is_official_source(n.url)
        c_off = config.is_official_source(cur.url)
        if (n_off and not c_off) or (n_off == c_off and bool(n.url) and not cur.url) \
                or (n_off == c_off and n.publish_date > cur.publish_date):
            dedup[key] = n

    # 2) 收费站处理：保留为线索但标注；若有同业主官方源则优先（已在去重中实现）
    # 质量闸门（用户铁律）：无真实URL或发布日期未经页面明文核实者不得进入简报；
    # 非辽宁省公告一律剔除（检索词含"辽宁"易召回外省同类文章）。
    other_provinces = ("宁夏", "吉林", "黑龙江", "北京", "河北", "山东", "河南",
                       "江苏", "浙江", "广东", "四川", "陕西", "山西", "内蒙古",
                       "天津", "上海", "重庆", "湖北", "湖南", "安徽", "福建",
                       "江西", "云南", "贵州", "广西", "甘肃", "青海", "新疆",
                       "西藏", "海南", "广东", "深圳", "广州")
    final = []
    for n in dedup.values():
        if not n.url or not n.date_verified:
            continue
        if any(p in n.title for p in other_provinces):
            continue
        if not (win_start <= n.publish_date <= win_end):
            continue
        n.is_paid = config.is_paid_aggregator(n.url)
        n.is_official = config.is_official_source(n.url)
        final.append(n)

    # 3) 官方源优先排序，收费站置后
    final.sort(key=lambda x: (not x.is_official, x.is_paid, -x.publish_date.toordinal()))
    logger.info("[search] 完成：%d queries × %d 引擎，原始 %d，归一化去重后 %d，窗口内 %d，官方源 %d",
                len(queries), len(config.ENGINES), len(all_notices), len(dedup), len(final),
                sum(1 for n in final if n.is_official))
    return final

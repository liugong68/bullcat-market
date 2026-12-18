"""官网连接：访问公告原发布网址，抓取一手正文并提取可操作尽调事实。

用户要求："工具使用完要到各学校、政府、国企、事业单位、医院、电力、
航空、运输、燃气、能源、水利等潜在招标人的官方网站，要有效连接。"

实现：
- 只抓官方源（gov.cn/edu.cn/ggzy/ccgp/国企官网），跳过收费聚合站；
- 提取：负责部门、联系人、联系电话、邮箱、报名时间/方式、报名地点、
  评分办法、服务期限、入围/中选代理机构、报价费率、金额；
- 对收费站线索，用标题+业主做定向检索回溯官方源URL。
"""

import re
import logging
from urllib.parse import quote, urlparse

import requests
from bs4 import BeautifulSoup

from . import config

logger = logging.getLogger(__name__)

# 尽调事实提取正则
RE_PATTERNS = {
    "联系人": re.compile(r"(?:联系人|项目联系人|联系人[（(][^）)]*[）)]?)[:：\s]{0,4}([\u4e00-\u9fa5]{2,4}(?:老师|先生|女士)?|[\u4e00-\u9fa5]{2,4})"),
    "电话": re.compile(r"(?:联系电话|电话|联系电话[（(][^）)]*[）)]?|手机)[:：\s]{0,4}([\d\-—,，；; ]{7,20})"),
    "邮箱": re.compile(r"([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})"),
    "部门": re.compile(r"([\u4e00-\u9fa5]{2,12}(?:处|科|办公室|中心|招标办|采购办|管理科|管理办公室))"),
    "地址": re.compile(r"(?:地址|报名地点|递交地点)[:：\s]{0,4}([\u4e00-\u9fa5\d]{4,40}(?:号|室|楼|大厦|中心|路|街))"),
    "金额": re.compile(r"(\d+(?:\.\d+)?\s*(?:万元|元|%|％))"),
}
RE_DEADLINE = re.compile(r"(20\d{2})年?(\d{1,2})月?(\d{1,2})日?[^。；]{0,20}(?:截止|递交|开标|响应|报名)")


def fetch_official_text(url: str, timeout: int = 20) -> str:
    """抓取官方页面正文；收费站返回空。"""
    if not url or config.is_paid_aggregator(url):
        return ""
    try:
        r = requests.get(url, headers=config.HEADERS, timeout=timeout)
        if r.status_code != 200:
            return ""
        soup = BeautifulSoup(r.content, "html.parser")
        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()
        text = soup.get_text(" ", strip=True)
        return text[:6000]
    except Exception as exc:
        logger.debug("[official] 抓取失败 %s: %s", url[:60], exc)
        return ""


def extract_facts(text: str) -> dict:
    """从一手正文提取可操作事实。"""
    facts = {k: [] for k in RE_PATTERNS}
    for key, pat in RE_PATTERNS.items():
        for m in pat.finditer(text):
            val = m.group(1).strip(" :：,，。")
            if val and val not in facts[key]:
                facts[key].append(val)
            if len(facts[key]) >= 4:
                break
    # 截止日期
    deadlines = []
    for m in RE_DEADLINE.finditer(text):
        try:
            deadlines.append(f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}")
        except ValueError:
            pass
    facts["截止日期"] = list(dict.fromkeys(deadlines))[:3]
    # 中选/入围代理机构
    agents = re.findall(r"([\u4e00-\u9fa5]{2,20}(?:招标代理|工程管理|项目管理|招投标|工程咨询)[\u4e00-\u9fa5]{0,8}(?:有限公司|有限责任公司|公司))", text)
    facts["中选代理"] = list(dict.fromkeys(agents))[:10]
    # 服务期限
    terms = re.findall(r"(?:服务期|履约期限|服务期限)[:：\s]{0,4}([^。；]{2,30})", text)
    facts["服务期限"] = list(dict.fromkeys(t.strip() for t in terms))[:2]
    return facts


def backtrack_official(title: str, owner: str, max_try: int = 3) -> str:
    """收费站线索回溯官方源：用标题在搜索引擎中找 gov/edu/ggzy 原始网址。"""
    if not title:
        return ""
    queries = [f'"{title[:30]}"', f"{owner} {title[:20]} 官方 公告"] if owner else [f'"{title[:30]}"']
    sess = requests.Session()
    for q in queries[:max_try]:
        try:
            r = sess.get("https://m.so.com/s?q=" + quote(q) + "&adv_t=m",
                         headers=config.HEADERS_MOBILE, timeout=config.REQUEST_TIMEOUT)
            from .multi_engine import _parse_360
            notes = _parse_360(r.text, __import__("datetime").date.today())
            for n in notes:
                if config.is_official_source(n.url):
                    return n.url
        except Exception as exc:
            logger.debug("[official] 回溯失败 q=%s: %s", q[:24], exc)
    return ""


def enrich_notice(notice) -> None:
    """对一条 Notice 做官网连接 + 事实提取，原地填充。"""
    url = notice.url
    # 收费站 → 先回溯官方源
    if notice.is_paid or not config.is_official_source(url):
        official = backtrack_official(notice.title, notice.owner_name)
        if official:
            notice.official_backtrack = official
            url = official
    text = fetch_official_text(url)
    if text:
        notice.official_text = text
    notice._facts = extract_facts(text) if text else {}

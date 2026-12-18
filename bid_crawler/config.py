"""配置：多引擎检索矩阵、收费站过滤、归一化去重、官网连接、近1月窗口。

核心任务定义（用户明确指定，勿改）：
检索"招标/采购/遴选招标代理公司"的公告或通知 —— 即业主单位公开遴选/入围/
比选/征集/入库招标代理机构、建立代理机构备选库的公告。为文星（招标代理
公司）寻找可投标的业务机会。不是普通工程/货物/服务项目招标公告。

全口径要求（用户最新指示）：
- 多引擎：360/必应/搜狗移动/百度移动 + 内置全网深搜（自动化任务中调用）
- 覆盖全行业潜在采购人：学校/政府/国企/事业单位/医院/电力/航空/运输/燃气/能源/水利
- 近1个月窗口；剔除收费聚合站，回溯官方原始发布网址；官网有效连接抓一手信息
"""

from pathlib import Path
from datetime import date, timedelta
import re

ROOT = Path(__file__).resolve().parent.parent

PROFILE_PATH = ROOT / "bid_crawler" / "data" / "辽宁文星招投标代理有限公司_能力档案.md"
SEED_PATH = ROOT / "bid_crawler" / "data" / "official_seed.json"   # 官网直连公告种子库
SEEN_PATH = ROOT / "bid_crawler" / "data" / "seen.json"
HISTORY_DIR = ROOT / "bid_crawler" / "data" / "history"
HISTORY_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR = ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 用户要求：只输出近1个月
LOOKBACK_DAYS = 30

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
HEADERS_MOBILE = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
REQUEST_DELAY = 1.5          # 提高间隔，规避搜索引擎反爬限流
REQUEST_TIMEOUT = 25
# UA 轮换池：降低被识别为爬虫的概率
UA_POOL = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Mobile Safari/537.36",
]

# 多引擎可编程检索入口（实测 2026-12-18）
# 谷歌国内SSL不可达、搜狐search.sohu.com无实质结果、百度/搜狗PC有验证码 →
# 采用移动版与必应；内置全网深搜工具在自动化任务中补充全口径与官网连接。
ENGINES = {
    "360": "https://m.so.com/s?q={q}&adv_t=m",          # adv_t=m = 近一个月
    "必应": "https://www.bing.com/search?q={q}&count=20",
    "搜狗移动": "https://m.sogou.com/web/searchList.jsp?keyword={q}",
    "百度移动": "https://m.baidu.com/s?word={q}",
}

# 收费/聚合站域名黑名单：可作线索发现，但不作为最终来源，需回溯官方源
PAID_AGGREGATORS = [
    "bidcenter", "qianlima", "okcis", "gxxszb", "jianyu360", "yfbzb",
    "infochina", "gxzbcg", "chinabidding", "bidnews", "bidizhaobiao",
    "yiliaozhaobiao", "aiqicha", "zhaobiao.", "bid.", "tender.",
    "51zb", "qianlima", "zbytb", "bidding", "chinabidding", "gongcheng",
]

# 官方/免费源域名特征：可直接作为原发布网址（gov/edu/公共资源交易/央国企官网）
OFFICIAL_HINTS = [
    "gov.cn", "edu.cn", "ggzy", "ccgp", "chinapost", "11185",
    ".org.cn", "com.cn/info", "医院", "水务", "热力", "燃气",
]

# 全口径行业潜在招标人
REGION_TERMS = [
    "辽宁", "沈阳", "大连", "鞍山", "抚顺", "本溪", "丹东", "锦州",
    "营口", "阜新", "辽阳", "盘锦", "铁岭", "朝阳", "葫芦岛",
]
INDUSTRY_TERMS = [
    "高校", "大学", "学院", "政府", "机关", "事业单位", "医院",
    "国企", "集团", "电力", "航空", "运输", "燃气", "能源", "水利",
    "交通", "水务", "热力", "住建", "生态环境", "农业农村",
]
ACTION_TERMS = [
    "招标代理机构遴选", "招标代理机构入围", "采购代理机构遴选",
    "代理机构比选", "代理机构征集", "代理机构入库", "代理机构备选库",
    "招标代理服务遴选", "代理机构选聘", "代理机构择优", "代理机构入围库",
]

# 强过滤
MUST_HAVE_AGENT = ["代理"]
SELECT_ACTIONS = [
    "遴选", "入围", "比选", "征集", "入库", "备选库", "备选名录",
    "选聘", "择优", "入围库", "框架协议", "定点", "候选库", "询比",
]
EXCLUDE_TERMS = [
    "中标结果", "成交结果", "废标", "流标", "终止公告",
    "遴选结果", "比选结果", "遴选项目结果", "入围结果", "遴选项目比选结果",
    "中选结果", "入选结果", "结果公示", "成交公示",
]
SEARCH_JUNK = [
    "360图片", "360文库", "360百科", "短视频大全", "高清在线观看",
    "百度百科", "百度地图", "知乎", "什么意思", "_img", "_图片",
    "大汇总", "总有一款", "进一步探索", "更多相关内容", "其他人还在搜",
    "百度经验", "文库", "知道", "贴吧",
]
NOTICE_GENRE = ["公告", "公示", "通知", "采购", "项目", "遴选", "比选"]


def build_queries(max_queries: int = 60) -> list[str]:
    """检索矩阵：地域×动作 + 行业×动作，全口径（政府/企业/各行业）。"""
    queries = []
    for region in REGION_TERMS[:3]:
        for action in ACTION_TERMS:
            queries.append(f"{region} {action} 公告")
    for region in REGION_TERMS[3:]:
        for action in ACTION_TERMS[:5]:
            queries.append(f"{region} {action} 公告")
    for ind in INDUSTRY_TERMS:
        for action in ACTION_TERMS[:4]:
            queries.append(f"辽宁 {ind} {action} 公告")
    seen, out = set(), []
    for q in queries:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out[:max_queries]


def is_target_notice(title: str) -> bool:
    """判断是否为"遴选招标代理机构"类机会公告（兼容搜索引擎空格切词）。"""
    c = title.replace(" ", "").replace("\u3000", "")
    if any(x in c for x in EXCLUDE_TERMS):
        return False
    if any(x in c for x in SEARCH_JUNK):
        return False
    return (any(x in c for x in MUST_HAVE_AGENT)
            and any(x in c for x in SELECT_ACTIONS)
            and any(x in c for x in NOTICE_GENRE))


def is_paid_aggregator(url: str) -> bool:
    """判断是否收费/聚合站（ não 可作为最终来源）。"""
    u = (url or "").lower()
    return any(p in u for p in PAID_AGGREGATORS)


def is_official_source(url: str) -> bool:
    """判断是否官方/免费原始发布源。"""
    u = (url or "").lower()
    if is_paid_aggregator(u):
        return False
    return any(h in u for h in OFFICIAL_HINTS)


def normalize_key(title: str) -> str:
    """归一化去重键：去空格、去来源后缀、去体裁词、去标点，保留业主+事项。
    解决同一公告被多站转载导致"重复太多"的问题。"""
    t = title.replace(" ", "").replace("\u3000", "")
    t = re.split(r"[-_—–|]", t)[0]                       # 去 "-辽宁招标网" 后缀
    t = re.sub(r"(招标|采购|遴选|比选)?(公告|公示|通知)$", "", t)
    t = re.sub(r"[（）()【】\[\]《》“”\"'，,。.、：:；;?？!！]", "", t)
    t = re.sub(r"(项目|公开|关于|的)$", "", t)
    return t


def window_dates(today: date | None = None) -> tuple[date, date]:
    today = today or date.today()
    return today - timedelta(days=LOOKBACK_DAYS - 1), today

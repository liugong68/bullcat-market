"""全口径网络检索配置：遴选招标代理机构公告（≠ 普通项目招标）。

核心任务定义（用户明确指定，最高优先级，勿改）：
检索招标 / 采购 / 遴选招标代理公司的公告或通知 —— 即业主单位公开遴选、
比选、征集、入围、入库招标代理机构，建立代理机构备选库 / 备选名录 /
框架协议备选库的公告。这是辽宁文星招投标代理有限公司要去投标争取的
「业务机会」，不是具体工程 / 货物 / 服务项目的招标公告。

全口径检索矩阵（分层覆盖，禁止简单截断导致维度缺失）：
  L1 地域层：辽宁省 + 14 地市 × 动作词
  L2 业主层：政府机关 / 事业单位 / 高校 / 医院 / 国企央企 五类全覆盖
  L3 平台层：官方交易平台（省/市公共资源交易、政府采购网、监管网、全国平台）
  L4 官网层：高校采购网、医院官网、邮政/人保/中烟/国网/交投等业主官网
  L5 补漏层：垂直/聚合平台线索发现，必须回溯官方源核验
  L6 状态层：终止/废标/流标/二次招标/结果公示/成交/中标候选人 单独标注
  L7 逐日层：当日及前 6 天按发布日期交叉检索
  L8 叫法层：各种叫法（备选库/备选名录/入围库/框架协议/选聘/择优/定点）
  L9 类别层：政府采购与工程建设两大类

窗口：默认近 7 天（与每日简报口径一致，可用 --lookback 覆盖）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import os
import re

ROOT = Path(__file__).resolve().parent.parent

PROFILE_PATH = ROOT / "bid_crawler" / "data" / "辽宁文星招投标代理有限公司_能力档案.md"
SEED_PATH = ROOT / "bid_crawler" / "data" / "official_seed.json"
SEEN_PATH = ROOT / "bid_crawler" / "data" / "seen.json"
HISTORY_DIR = ROOT / "bid_crawler" / "data" / "history"
HISTORY_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR = ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 每日情报标准窗口：近 7 天新发布
LOOKBACK_DAYS = 7

# 云端部署兜底：GitHub Actions 的 workflow 文件由 App 权限管理，
# 本机 PAT 无 workflow scope，故在云端运行时由代码侧强制生效全口径矩阵，
# 避免旧 workflow 的 --queries 40/--limit 10 截断检索维度与尽调条数。
CLOUD_MIN_QUERIES = 120
CLOUD_MIN_ANALYZE_LIMIT = 20


def effective_queries(max_queries: int) -> int:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return max(max_queries, CLOUD_MIN_QUERIES)
    return max_queries


def effective_analyze_limit(limit: int) -> int:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return max(limit, CLOUD_MIN_ANALYZE_LIMIT)
    return limit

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
REQUEST_DELAY = 0.6
REQUEST_TIMEOUT = 10
# 并发度：保证 120 条检索 + 27 平台探测 + 回溯可在数分钟内完成，
# 满足 GitHub Actions 每日定时与 30 分钟超时约束。
CONCURRENCY = 4
PORTAL_CONCURRENCY = 6
BACKTRACK_LIMIT = 8
BACKTRACK_CONCURRENCY = 4
UA_POOL = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Mobile Safari/537.36",
]

# 可编程多引擎入口；内置全网深搜在自动化任务中补充全口径与官网直连核验
ENGINES = {
    "360": "https://m.so.com/s?q={q}&adv_t=m",
    "必应": "https://www.bing.com/search?q={q}&count=20",
    "搜狗移动": "https://m.sogou.com/web/searchList.jsp?keyword={q}",
    "百度移动": "https://m.baidu.com/s?word={q}",
}

# ---------------------------------------------------------------------------
# 一、五类业主（全覆盖）
# ---------------------------------------------------------------------------
OWNER_TYPES: dict[str, dict] = {
    "政府机关": {
        "keywords": ["省政府", "厅", "局", "委员会", "人民政府", "办事处", "管委会", "财政局", "住建局", "交通运输局", "农业农村局", "生态环境局", "水务局", "发改委"],
        "query_terms": ["政府机关", "省厅", "市县政府工作部门", "财政局", "住建局", "交通运输局"],
        "examples": [],
    },
    "事业单位": {
        "keywords": ["事业单位", "服务中心", "交易中心", "监测中心", "水文局", "发展服务中心", "公共资源交易", "管理中心", "事务中心", "疾控中心", "研究院"],
        "query_terms": ["事业单位", "公共资源交易中心", "发展服务中心", "监测中心", "水文局"],
        "examples": ["农业农村综合服务中心", "城乡建设发展服务中心", "交通运输服务中心", "城市建设服务中心"],
    },
    "高校": {
        "keywords": ["大学", "学院", "高等专科学校", "高职", "职业技术学院", "学校", "附中"],
        "query_terms": ["高校", "大学", "学院", "高等专科学校", "职业技术学院"],
        "examples": ["大连理工", "东北大学", "辽宁大学", "辽宁师范大学", "沈阳工程学院",
                     "辽宁省交通高等专科学校", "沈阳工业大学", "大连工业大学", "鲁迅美术学院",
                     "辽宁建筑职业学院", "辽宁金融职业学院", "辽宁石油化工大学", "阜新高等专科学校"],
    },
    "医院": {
        "keywords": ["医院", "疾控", "医疗健康集团", "卫生院", "保健院", "附属"],
        "query_terms": ["医院", "医科大学附属医院", "疾控中心", "医疗健康集团", "卫生健康"],
        "examples": ["中国医科大学附属", "辽宁省人民医院", "大连医科大学附属", "锦州医科大学附属",
                     "朝阳市双塔区人民医院", "辽化医院"],
    },
    "国企/央企": {
        "keywords": ["集团", "有限公司", "国企", "央企", "邮政", "人保", "烟草", "中烟", "国网", "移动", "联通", "电信", "交投", "城投", "水务集团", "旅游集团", "热源", "热力", "供应链"],
        "query_terms": ["国企", "央企", "中国邮政", "人保", "中烟", "国网", "交投", "城投", "热源"],
        "examples": ["中国邮政", "人保财险", "辽宁交投", "辽宁城投", "兴城热源电力", "辽化", "中烟"],
    },
}
OWNER_TYPE_NAMES = list(OWNER_TYPES.keys())

# ---------------------------------------------------------------------------
# 二、辽宁省 14 地市
# ---------------------------------------------------------------------------
LIAONING_CITIES = [
    "沈阳", "大连", "鞍山", "抚顺", "本溪", "丹东", "锦州",
    "营口", "阜新", "辽阳", "盘锦", "铁岭", "朝阳", "葫芦岛",
]
REGION_TERMS = ["辽宁"] + LIAONING_CITIES

# ---------------------------------------------------------------------------
# 三、平台矩阵（官方交易平台 / 业主官网 / 垂直聚合补漏）
# ---------------------------------------------------------------------------
PLATFORMS: dict[str, list[dict]] = {
    "官方交易平台": [
        {"name": "辽宁省公共资源交易中心", "domain": "ggzy.ln.gov.cn", "url": "https://ggzy.ln.gov.cn/"},
        {"name": "大连公共资源交易中心", "domain": "ggzyjy.dl.gov.cn", "url": "https://ggzyjy.dl.gov.cn/"},
        {"name": "葫芦岛公共资源交易中心", "domain": "hldggzyjyzx.com.cn", "url": "https://www.hldggzyjyzx.com.cn/"},
        {"name": "朝阳市公共资源交易网", "domain": "cysggzy.cn", "url": "http://cysggzy.cn/"},
        {"name": "锦州市公共资源交易中心", "domain": "ggzyjz.cn", "url": "https://ggzyjz.cn/"},
        {"name": "辽宁公共资源交易网", "domain": "ggzymlw.com", "url": "https://www.ggzymlw.com/"},
        {"name": "中国政府采购网辽宁分网", "domain": "ccgp-liaoning.gov.cn", "url": "https://www.ccgp-liaoning.gov.cn/"},
        {"name": "中国政府采购网", "domain": "ccgp.gov.cn", "url": "https://www.ccgp.gov.cn/"},
        {"name": "辽宁省招标投标监管网", "domain": "lntb.gov.cn", "url": "https://www.lntb.gov.cn/"},
        {"name": "中国招标投标公共服务平台", "domain": "cebpubservice.com", "url": "https://www.cebpubservice.com/"},
    ],
    "业主官网": [
        {"name": "中国邮政采购平台", "domain": "cg.11185.cn", "url": "https://cg.11185.cn/"},
        {"name": "人保e采", "domain": "ec.picc.com", "url": "https://ec.picc.com/"},
        {"name": "中烟电子采购平台", "domain": "cgjy.tobacco.com.cn", "url": "https://cgjy.tobacco.com.cn/"},
        {"name": "国网电子商务平台", "domain": "ecp.sgcc.com.cn", "url": "https://ecp.sgcc.com.cn/"},
        {"name": "辽宁交投", "domain": "lnjttz.cn", "url": "https://www.lnjttz.cn/"},
        {"name": "大连理工大学采购网", "domain": "dlut.edu.cn", "url": "https://www.dlut.edu.cn/"},
        {"name": "东北大学采购网", "domain": "neu.edu.cn", "url": "https://www.neu.edu.cn/"},
    ],
    "垂直/聚合补漏": [
        {"name": "国信招投标", "domain": "gxzbcg.net"},
        {"name": "剑鱼标讯", "domain": "jianyu360.cn"},
        {"name": "千里马招标网", "domain": "qianlima.com"},
        {"name": "必联网", "domain": "ebnew.com"},
        {"name": "中国招标网", "domain": "chinabidding.com.cn"},
        {"name": "百炼智能", "domain": "bailian.com"},
        {"name": "天眼查/水滴标讯", "domain": "tianyancha.com"},
        {"name": "招标采购导航网", "domain": "gxxszb.com"},
        {"name": "医疗招标网", "domain": "yiliaozhaobiao.com"},
        {"name": "91招标网", "domain": "91jinshu.com"},
    ],
}

OFFICIAL_DOMAINS = [p["domain"] for p in PLATFORMS["官方交易平台"]]
OWNER_PORTAL_DOMAINS = [p["domain"] for p in PLATFORMS["业主官网"]]
AGGREGATOR_DOMAINS = [p["domain"] for p in PLATFORMS["垂直/聚合补漏"]]

# 收费/聚合站域名：仅作线索发现，不作为最终来源，须回溯官方源
PAID_AGGREGATORS = AGGREGATOR_DOMAINS + [
    "bidcenter", "okcis", "yfbzb", "infochina", "bidnews", "bidizhaobiao",
    "aiqicha", "zhaobiao.", "bid.", "tender.", "51zb", "zbytb", "bidding",
    "gongcheng", "qcc.com", "qixin.com", "shuidi.cn", "zyzbcg.cn", "zyztb.com.cn",
    "gxzbcg.net.cn", "chaoyang.zbytb.com", "biaozhaozhao.com",
]

# 官方/免费源域名特征
OFFICIAL_HINTS = [
    "gov.cn", "edu.cn", "ggzy", "ccgp", "chinapost", "11185",
    "picc.com", "tobacco.com.cn", "sgcc.com.cn", "lnjttz.cn",
    "org.cn", "jyzx", "ggzyjy", "lntb.gov.cn", "cebpubservice.com",
]

# ---------------------------------------------------------------------------
# 四、关键词矩阵：动作词 / 代理对象 / 状态词 / 类别词
# ---------------------------------------------------------------------------
SELECT_ACTIONS = [
    "遴选", "入围", "比选", "征集", "入库", "备选库", "备选名录",
    "选聘", "择优", "入围库", "框架协议", "定点", "候选库", "询比", "选库",
]
AGENT_TERMS = [
    "招标代理", "采购代理", "代理机构", "代理公司", "代理服务",
    "中介服务", "招标代理机构", "采购代理机构",
]
ACTION_TERMS = [
    "招标代理机构遴选", "招标代理机构入围", "采购代理机构遴选",
    "代理机构比选", "代理机构征集", "代理机构入库", "代理机构备选库",
    "招标代理服务遴选", "代理机构选聘", "代理机构择优", "代理机构入围库",
    "招标代理框架协议", "采购代理框架协议", "代理机构备选名录",
]
STATUS_TERMS = {
    "结果": ["结果公告", "结果公示", "成交公告", "中选公告", "入围名单", "中标候选人", "成交结果"],
    "异常": ["终止", "废标", "流标", "二次招标", "重新招标", "变更公告", "澄清公告", "更正公告"],
}
CATEGORY_HINTS = {
    "政府采购": ["政府采购", "采购代理", "ccgp", "财政", "框架协议采购", "政府采购网"],
    "工程建设": ["工程建设", "工程施工", "建设工程", "招标代理", "住建", "公共资源交易", "发改", "造价"],
}
SEARCH_JUNK = [
    "360图片", "360文库", "360百科", "短视频大全", "高清在线观看",
    "百度百科", "百度地图", "知乎", "什么意思", "_img", "_图片",
    "大汇总", "总有一款", "进一步探索", "更多相关内容", "其他人还在搜",
    "百度经验", "文库", "知道", "贴吧", "怎么考", "资格证",
]
NOTICE_GENRE = ["公告", "公示", "通知", "采购", "项目", "遴选", "比选", "征集"]
# 跨省干扰（仅用于标题开头/主体判定，避免误杀含外省协办字样的辽宁公告）
OTHER_PROVINCES = (
    "宁夏", "吉林", "黑龙江", "北京", "河北", "山东", "河南", "江苏", "浙江",
    "广东", "四川", "陕西", "山西", "内蒙古", "天津", "上海", "重庆", "湖北",
    "湖南", "安徽", "福建", "江西", "云南", "贵州", "广西", "甘肃", "青海",
    "新疆", "西藏", "海南", "深圳", "广州",
)


@dataclass(frozen=True)
class QuerySpec:
    """一条结构化检索式，携带其覆盖的维度标签，用于覆盖度校验。"""
    q: str
    layer: str
    owner_type: str = ""
    city: str = ""
    platform: str = ""
    status_dim: str = ""
    category: str = ""
    date_hint: str = ""


def _all_query_specs() -> list[QuerySpec]:
    """生成完整全口径检索矩阵（不做截断，供覆盖度统计与按需配额抽取）。"""
    specs: list[QuerySpec] = []
    seen: set[str] = set()

    def add(q: str, layer: str, **kw) -> None:
        if q not in seen:
            seen.add(q)
            specs.append(QuerySpec(q=q, layer=layer, **kw))

    # L1 地域 × 动作（辽宁 + 14 地市全覆盖）
    for city in REGION_TERMS:
        for act in ACTION_TERMS:
            add(f"{city} {act} 公告", "L1-地域", city=city)

    # L2 五类业主 × 动作（政府/事业/高校/医院/国企央企）
    for otype, cfg in OWNER_TYPES.items():
        for ot in cfg["query_terms"]:
            for act in ["招标代理机构遴选", "代理机构入围", "代理机构比选", "代理机构备选库"]:
                add(f"辽宁 {ot} {act} 公告", "L2-业主", owner_type=otype)
        for ex in cfg.get("examples", []):
            add(f"{ex} 招标代理机构 遴选 OR 入围 OR 比选", "L2-业主", owner_type=otype)

    # L3 官方交易平台 × 动作（官方交易平台全覆盖）
    for p in PLATFORMS["官方交易平台"]:
        for act in ["招标代理机构", "采购代理机构", "代理机构遴选", "框架协议"]:
            add(f"site:{p['domain']} {act} 遴选 OR 入围 OR 征集", "L3-官方平台", platform=p["name"])

    # L4 业主官网 × 动作（央国企采购平台 + 高校/医院官网）
    for p in PLATFORMS["业主官网"]:
        add(f"site:{p['domain']} 招标代理 遴选 OR 入围 OR 备选库", "L4-业主官网", platform=p["name"])
    for otype in ("高校", "医院"):
        for term in OWNER_TYPES[otype]["query_terms"]:
            add(f"辽宁 {term} 官网 招标代理机构 遴选 OR 入围 OR 征集", "L4-业主官网", owner_type=otype)

    # L5 垂直/聚合补漏（线索发现，强制回溯官方源）
    for p in PLATFORMS["垂直/聚合补漏"]:
        add(f"site:{p['domain']} 辽宁 招标代理机构 遴选 OR 入围", "L5-聚合补漏", platform=p["name"])

    # L6 状态变更单独检索
    for st, words in STATUS_TERMS.items():
        for w in words:
            add(f"辽宁 招标代理机构 {w} 2026 OR 2027", "L6-状态变更", status_dim=st)

    # L7 逐日检索（当日及前 6 天）
    today = date.today()
    for delta in range(LOOKBACK_DAYS):
        d = (today - timedelta(days=delta)).isoformat()
        add(f"辽宁 招标代理机构 遴选 OR 入围 \"{d}\"", "L7-逐日", date_hint=d)

    # L8 各种叫法补漏
    for act in ["备选库", "备选名录", "入围库", "框架协议", "选聘", "择优", "定点", "中介库", "代理服务库"]:
        add(f"辽宁 \"{act}\" 招标代理机构 公告", "L8-叫法")

    # L9 政府采购与工程建设两大类
    for cat, hints in CATEGORY_HINTS.items():
        for h in hints[:3]:
            add(f"辽宁 {h} 代理机构 遴选 OR 入围 OR 征集 公告", "L9-类别", category=cat)

    return specs


FULL_MATRIX: list[QuerySpec] = _all_query_specs()


def _round_robin_quota(specs: list[QuerySpec], max_queries: int) -> list[QuerySpec]:
    """按层 + 层内子维度轮询配额，确保任何 max_queries 下每层、每地市、每类业主均被覆盖。"""
    if max_queries >= len(specs):
        return list(specs)
    by_layer: dict[str, list[QuerySpec]] = {}
    for s in specs:
        by_layer.setdefault(s.layer, []).append(s)
    buckets: dict[str, list[QuerySpec]] = {}
    for layer, items in by_layer.items():
        sub: dict[str, list[QuerySpec]] = {}
        for s in items:
            sub_key = s.city or s.owner_type or s.platform or s.date_hint or s.category or s.status_dim or "_"
            sub.setdefault(sub_key, []).append(s)
        ordered: list[QuerySpec] = []
        max_len = max(len(v) for v in sub.values())
        for i in range(max_len):
            for key in sub:
                if i < len(sub[key]):
                    ordered.append(sub[key][i])
        buckets[layer] = ordered
    out: list[QuerySpec] = []
    layers = list(buckets.keys())
    idx = 0
    while len(out) < max_queries:
        progressed = False
        for layer in layers:
            if idx < len(buckets[layer]) and len(out) < max_queries:
                out.append(buckets[layer][idx])
                progressed = True
        if not progressed:
            break
        idx += 1
    return out


def build_queries(max_queries: int = 120) -> list[str]:
    """兼容旧入口：返回按分层轮询抽取的检索式字符串列表。"""
    return [s.q for s in build_query_specs(max_queries)]


def build_query_specs(max_queries: int = 120) -> list[QuerySpec]:
    return _round_robin_quota(FULL_MATRIX, max_queries)


def coverage_summary(specs: list[QuerySpec]) -> dict:
    """检索覆盖度自检：验证五类业主、14 地市、三类平台、两大类、状态层是否齐全。"""
    cities = {s.city for s in specs if s.city}
    owner_types = {s.owner_type for s in specs if s.owner_type}
    platforms = {s.platform for s in specs if s.platform}
    categories = {s.category for s in specs if s.category}
    statuses = {s.status_dim for s in specs if s.status_dim}
    dates = {s.date_hint for s in specs if s.date_hint}
    return {
        "total_queries": len(specs),
        "full_matrix_size": len(FULL_MATRIX),
        "layers": sorted({s.layer for s in specs}),
        "owner_types": sorted(owner_types),
        "owner_types_complete": set(OWNER_TYPE_NAMES) <= owner_types,
        "cities_covered": len(cities),
        "cities_complete": set(LIAONING_CITIES) <= cities,
        "platforms_covered": len(platforms),
        "official_platforms_covered": len({p["name"] for p in PLATFORMS["官方交易平台"]} & platforms),
        "owner_portals_covered": len({p["name"] for p in PLATFORMS["业主官网"]} & platforms),
        "aggregators_covered": len({p["name"] for p in PLATFORMS["垂直/聚合补漏"]} & platforms),
        "categories": sorted(categories),
        "status_dims": sorted(statuses),
        "daily_dates": len(dates),
    }


def is_target_notice(title: str, snippet: str = "") -> bool:
    """判断是否为「遴选招标代理机构」相关公告（核心机会或状态变更）。"""
    c = (title or "").replace(" ", "").replace("\u3000", "")
    s = (snippet or "").replace(" ", "").replace("\u3000", "")
    combined = c + s
    if any(x in c for x in SEARCH_JUNK):
        return False
    if "代理" not in c:
        return False
    if not any(x in combined for x in SELECT_ACTIONS):
        return False
    return any(x in combined for x in NOTICE_GENRE) or any(x in c for x in AGENT_TERMS)


def classify_notice(title: str, snippet: str = "", url: str = "") -> dict:
    """分类：政府采购/工程建设、五类业主、状态标记、是否为核心代理遴选机会。"""
    c = (title or "").replace(" ", "").replace("\u3000", "")
    s = (snippet or "").replace(" ", "")
    u = (url or "").lower()
    text = c + s

    status = "新增"
    if any(k in c for k in STATUS_TERMS["异常"]):
        status = "状态变更·异常"
    elif any(k in c for k in STATUS_TERMS["结果"]):
        status = "状态变更·结果"

    is_core = ("代理" in c and any(k in c for k in SELECT_ACTIONS)
               and status == "新增")

    cat_scores = {
        cat: sum(1 for h in hints if h in text or h in u)
        for cat, hints in CATEGORY_HINTS.items()
    }
    if "ccgp" in u or "政府采购" in text:
        category = "政府采购"
    elif cat_scores["工程建设"] > cat_scores["政府采购"] or any(
        k in u for k in ("ggzy", "jyzx", "lntb.gov.cn")):
        category = "工程建设"
    elif cat_scores["政府采购"] > 0:
        category = "政府采购"
    else:
        category = "未分类"

    owner_type = ""
    for otype, cfg in OWNER_TYPES.items():
        if any(k in c for k in cfg["keywords"]):
            owner_type = otype
            break
    if not owner_type:
        for otype in ("高校", "医院", "政府机关", "事业单位", "国企/央企"):
            if any(ex in c for ex in OWNER_TYPES[otype].get("examples", [])):
                owner_type = otype
                break

    location = next((r for r in REGION_TERMS if r in c), "辽宁")
    return {
        "category": category,
        "owner_type": owner_type or "待核实",
        "status": status,
        "is_core": is_core,
        "location": location,
    }


def is_liaoning_notice(title: str, url: str = "", location: str = "") -> bool:
    """剔除跨省干扰，同时保留未标地市但来源为辽宁平台的公告。"""
    c = (title or "").replace(" ", "")
    prefix = c[:14]
    if any(p in prefix for p in OTHER_PROVINCES) and "辽宁" not in prefix:
        return False
    if any(r in c for r in REGION_TERMS) or location in REGION_TERMS:
        return True
    u = (url or "").lower()
    return any(h in u for h in OFFICIAL_HINTS) and not any(p in u for p in OTHER_PROVINCES)


def is_paid_aggregator(url: str) -> bool:
    u = (url or "").lower()
    return any(p in u for p in PAID_AGGREGATORS)


def is_official_source(url: str) -> bool:
    u = (url or "").lower()
    if not u or is_paid_aggregator(u):
        return False
    return any(h in u for h in OFFICIAL_HINTS)


def normalize_key(title: str) -> str:
    """归一化去重键：去空格、去来源后缀、去体裁词、去标点，保留业主+事项。"""
    t = (title or "").replace(" ", "").replace("\u3000", "")
    t = re.split(r"[-_—–|]", t)[0]
    t = re.sub(r"(招标|采购|遴选|比选)?(公告|公示|通知)$", "", t)
    t = re.sub(r"[（）()【】\[\]《》“”\"'，,。.、：:；;?？!！]", "", t)
    t = re.sub(r"(项目|公开|关于|的)$", "", t)
    return t


def window_dates(today: date | None = None, lookback: int | None = None) -> tuple[date, date]:
    today = today or date.today()
    days = lookback or LOOKBACK_DAYS
    return today - timedelta(days=days - 1), today

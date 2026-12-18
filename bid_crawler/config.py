"""配置：检索矩阵、过滤规则、路径、分析基准。

核心任务定义（用户明确指定，勿改）：
检索"招标/采购/遴选招标代理公司"的公告或通知 —— 即业主单位公开遴选/入围/
比选/征集/入库招标代理机构、建立代理机构备选库的公告。为文星（招标代理
公司）寻找可投标的业务机会。不是普通工程/货物/服务项目招标公告。
"""

from pathlib import Path
from datetime import date, timedelta

ROOT = Path(__file__).resolve().parent.parent

PROFILE_PATH = ROOT / "bid_crawler" / "data" / "辽宁文星招投标代理有限公司_能力档案.md"
SEEN_PATH = ROOT / "bid_crawler" / "data" / "seen.json"
HISTORY_DIR = ROOT / "bid_crawler" / "data" / "history"
HISTORY_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR = ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

LOOKBACK_DAYS = 7

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
REQUEST_DELAY = 0.6
REQUEST_TIMEOUT = 25

# 全网发现入口：360 搜索（实测稳定命中代理机构遴选公告）
SOGOU_BASE = "https://www.so.com/s?q="
BING_BASE = "https://www.bing.com/search?q="

# 检索关键词矩阵：主体(地域×业主类型) × 动作(遴选/入围...) × 对象(代理机构)
# 每个组合独立检索，扩大召回，覆盖政府机关与全口径企业
REGION_TERMS = [
    "辽宁", "沈阳", "大连", "鞍山", "抚顺", "本溪", "丹东", "锦州",
    "营口", "阜新", "辽阳", "盘锦", "铁岭", "朝阳", "葫芦岛",
]
OWNER_TERMS = [
    "", "政府", "机关", "事业单位", "高校", "大学", "学院", "医院",
    "国企", "集团", "公司", "税务局", "中心医院", "管理局",
]
ACTION_TERMS = [
    "招标代理机构遴选", "招标代理机构入围", "采购代理机构遴选",
    "代理机构比选", "代理机构征集", "代理机构入库", "代理机构备选库",
    "招标代理服务遴选", "代理机构选聘", "代理机构择优", "代理机构入围库",
]

# 生成检索 query（控制总量，避免每次跑几百个请求）
def build_queries(max_queries: int = 40) -> list[str]:
    """生成检索查询列表：地域×核心动作优先，再补业主类型。"""
    queries = []
    # 第一优先级：辽宁/沈阳/大连 + 全部动作
    for region in ["辽宁", "沈阳", "大连"]:
        for action in ACTION_TERMS:
            queries.append(f"{region} {action} 公告")
    # 第二优先级：其余地市 + 高频动作
    for region in REGION_TERMS[3:]:
        for action in ACTION_TERMS[:4]:
            queries.append(f"{region} {action} 公告")
    # 第三优先级：业主类型 × 核心动作（全省口径）
    for owner in OWNER_TERMS[1:8]:
        queries.append(f"辽宁 {owner} 招标代理机构 遴选 入围 公告")
    # 去重并限量
    seen, out = set(), []
    for q in queries:
        if q not in seen:
            seen.add(q)
            out.append(q)
    return out[:max_queries]

# 强过滤：标题必须命中"代理"且命中遴选类动作，才保留
MUST_HAVE_AGENT = ["代理"]
SELECT_ACTIONS = [
    "遴选", "入围", "比选", "征集", "入库", "备选库", "备选名录",
    "选聘", "择优", "入围库", "框架协议", "定点", "候选库", "遴选入库",
]
# 明确排除：中标结果/成交公告里的"代理机构"只是项目信息，非遴选机会
EXCLUDE_TERMS = [
    "中标结果", "成交结果", "废标", "流标", "终止公告",
    "遴选结果", "比选结果", "遴选项目结果", "入围结果", "遴选项目比选结果",
    "中选结果", "入选结果", "结果公示",
]
# 搜索引擎自身聚合页/无关内容，必须剔除
SEARCH_JUNK = [
    "360图片", "360文库", "360百科", "短视频大全", "高清在线观看",
    "百度百科", "百度地图", "知乎", "什么意思", "_img", "_图片",
    "大汇总", "总有一款", "进一步探索", "更多相关内容",
]

# 真实公告标题含"公告/公示"体裁词或业主单位特征；聚合页已被 SEARCH_JUNK 排除
NOTICE_GENRE = ["公告", "公示", "通知", "采购", "项目"]


def is_target_notice(title: str) -> bool:
    """判断标题是否为"遴选招标代理机构"类机会公告。

    搜索引擎标题常把词用空格切开（如"招标代理 遴选"），故先在紧凑串上匹配。
    """
    compact = title.replace(" ", "").replace("\u3000", "")
    if any(x in compact for x in EXCLUDE_TERMS):
        return False
    if any(x in compact for x in SEARCH_JUNK):
        return False
    has_agent = any(x in compact for x in MUST_HAVE_AGENT)
    has_action = any(x in compact for x in SELECT_ACTIONS)
    has_genre = any(x in compact for x in NOTICE_GENRE)
    return has_agent and has_action and has_genre


def window_dates(today: date | None = None) -> tuple[date, date]:
    today = today or date.today()
    return today - timedelta(days=LOOKBACK_DAYS - 1), today

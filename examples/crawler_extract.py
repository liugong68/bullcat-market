"""爬虫场景示例：抓取网页后，用 TokenHub 做信息结构化抽取。

演示「抓取 -> AI 抽取 -> 结构化输出」的完整链路。
"""

import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tokenhub import TokenHubClient

# 模拟一段爬虫抓到的商品文本（实际项目中替换为 requests/bs4 抓取结果）
crawled_text = """
商品名称：Apple AirPods Pro 2 无线耳机
现价：1699 元（原价 1899 元）
店铺：Apple Store 官方旗舰店
评分：4.9 分，共 2.3 万条评价
发货地：上海
"""

client = TokenHubClient()
fields = ["商品名称", "现价", "原价", "店铺", "评分", "评价数", "发货地"]
result = client.extract(crawled_text, fields)

try:
    parsed = json.loads(result)
    print(json.dumps(parsed, ensure_ascii=False, indent=2))
except json.JSONDecodeError:
    print("模型未返回合法 JSON，原始输出：")
    print(result)

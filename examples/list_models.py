"""查询当前站点可用模型列表。

用途：核对控制台里领取的模型对应的准确 model 标识（截图里的中文名不是 API 用的标识）。
运行前先设置 TOKENHUB_API_KEY 环境变量。
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tokenhub import TokenHubClient

client = TokenHubClient()
models = client.list_models()
print(f"共 {len(models)} 个模型：\n")
for item in models:
    status = item.get("status", "-")
    print(f"  {item['id']:<40} status={status}")

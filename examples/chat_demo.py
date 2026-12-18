"""基础对话示例：验证 TokenHub 是否调通。"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tokenhub import TokenHubClient

client = TokenHubClient()
reply = client.chat(
    "把这句话改写成正式书面语：这玩意儿挺好使的。",
    system="你是中文润色助手。",
)
print(reply)

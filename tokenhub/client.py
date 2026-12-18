"""TokenHub 客户端：基于 OpenAI 兼容协议封装腾讯云 TokenHub。

设计原则：
- 密钥只从环境变量读取，绝不明文写入代码或仓库。
- Base URL 与 API Key 必须属于同一站点，否则接口返回 401002。
- model 使用平台模型标识（如 hy4、hy4-flash），以控制台「在线推理」为准。
"""

import os
from openai import OpenAI
from dotenv import load_dotenv

# 自动加载项目根目录下的 .env（若存在）
load_dotenv()


# 站点地址：广州（中国大陆）。如需全球资源，改为 tokenhub-intl.tencentcloudmaas.com。
DEFAULT_BASE_URL = "https://tokenhub.tencentmaas.com/v1"


class TokenHubClient:
    """腾讯云 TokenHub 的轻量客户端，兼容 OpenAI SDK。"""

    def __init__(self, api_key=None, base_url=None, model=None):
        # 密钥读取优先级：显式传参 > 环境变量 TOKENHUB_API_KEY
        self.api_key = api_key or os.environ.get("TOKENHUB_API_KEY")
        if not self.api_key:
            raise ValueError(
                "未找到 API Key，请设置环境变量 TOKENHUB_API_KEY，"
                "或在构造时显式传入 api_key 参数。"
            )

        self.base_url = base_url or os.environ.get(
            "TOKENHUB_BASE_URL", DEFAULT_BASE_URL
        )
        self.model = model or os.environ.get("TOKENHUB_MODEL", "hy4")

        self.client = OpenAI(api_key=self.api_key, base_url=self.base_url)

    def list_models(self):
        """列出当前站点可用的模型标识，用于核对 model 参数。

        返回 status 为 online 的模型才可直接调用。
        """
        models = self.client.models.list()
        result = []
        for m in models.data:
            item = {"id": m.id}
            status = getattr(m, "status", None)
            if status is not None:
                item["status"] = status
            result.append(item)
        return result

    def chat(self, prompt, system=None, max_tokens=1024, **kwargs):
        """单轮文本对话，返回模型回复文本。"""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        resp = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            max_tokens=max_tokens,
            **kwargs,
        )
        return resp.choices[0].message.content

    def extract(self, text, fields, system=None):
        """从文本中抽取结构化字段，返回 JSON 字符串。

        fields: 需要抽取的字段名列表，如 ["标题", "价格", "日期"]。
        """
        fields_text = "、".join(fields)
        sys_msg = system or (
            "你是信息抽取助手。只输出一个合法 JSON 对象，"
            "不要输出任何解释文字。找不到的字段值置为空字符串。"
        )
        prompt = f"请从下面的文本中抽取这些字段：{fields_text}\n\n文本：\n{text}"
        return self.chat(prompt, system=sys_msg)

    def summarize(self, text, max_tokens=512):
        """对长文本做摘要。"""
        return self.chat(
            f"请用简洁的中文总结以下文本要点：\n\n{text}",
            system="你是摘要助手，只输出摘要正文。",
            max_tokens=max_tokens,
        )


if __name__ == "__main__":
    client = TokenHubClient()
    print("当前模型：", client.model)
    print("回复：", client.chat("用一句话介绍你自己。"))

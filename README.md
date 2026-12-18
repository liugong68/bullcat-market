# bullcat-market

爬虫数据采集项目。本模块封装腾讯云 TokenHub（OpenAI 兼容协议），为采集流程提供 AI 抽取、摘要等能力。

## 一、准备密钥

1. 在腾讯云 TokenHub 控制台创建 API Key，并在「在线推理」中开通要用的模型。
2. 复制环境变量模板并填写：

```bash
cp .env.example .env
# 编辑 .env，把 TOKENHUB_API_KEY 替换为你的真实密钥
```

密钥只从环境变量读取，**不要写进代码、不要提交 .env 文件**。

## 二、安装依赖

```bash
pip install -r requirements.txt
```

## 三、核对模型标识

截图里的中文名（Hy4 flash、DeepSeek-V4.1-Flash 等）不是 API 使用的标识。运行下面的命令获取准确的 `model` 值：

```bash
python examples/list_models.py
```

把输出的模型 id 填入 `.env` 的 `TOKENHUB_MODEL`。

## 四、使用示例

```bash
# 基础对话（验证连通）
python examples/chat_demo.py

# 爬虫场景：文本 -> 结构化抽取
python examples/crawler_extract.py
```

代码中调用：

```python
from tokenhub import TokenHubClient

client = TokenHubClient()          # 自动读取 .env 中的密钥与模型
reply = client.chat("你好")
data = client.extract(text, ["标题", "价格", "日期"])
summary = client.summarize(long_text)
```

## 五、常见错误

| 错误码 | 含义 | 处理 |
|--------|------|------|
| 401002 | API Key 与站点不匹配 | Key 与 base_url 必须同站点（广州 Key 配广州地址） |
| 401 | 鉴权失败 | 检查 Key 是否完整、请求头是否为 Bearer |
| 402 | 模型未开通 | 到控制台「在线推理」开通对应模型 |
| 429 | 请求限流 | 按 Retry-After 做指数退避重试 |

## 六、站点地址

- 广州（中国大陆）：`https://tokenhub.tencentmaas.com/v1`
- 新加坡（全球）：`https://tokenhub-intl.tencentcloudmaas.com/v1`

两个站点的 Key 不互通。

## 七、额度说明

新用户福利 33 款模型各 100 万 tokens，有效期至 2027-12-18，过期未用额度失效。

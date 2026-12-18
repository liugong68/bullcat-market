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

---

## 八、招标代理业务机会情报（bid_crawler）

> 角色：辽宁文星招投标代理有限公司总经理的情报助理。
> 检索"遴选招标代理机构"公告，为文星找可投标的代理业务机会。
> ❌ 不是普通工程项目招标公告。

### 任务定义（勿改）
检索业主公开**遴选/入围/比选/征集/入库/备选库招标代理机构**的公告或通知，政府机关与企业全口径，覆盖辽宁省及14地市。对每条机会的**招标人（业主）做尽调八项**。

### 数据源
- 主力：360 搜索全网发现（关键词矩阵 = 地域 × 业主类型 × 遴选动作），命中后按体裁与业主特征清洗去重。
- 实测：百度有验证码、必应中文招标检索质量差、中国政府采购网有反爬，故以 360 为主。
- 局限：部分 SPA + 验证码站点无法纯程序抓取，此类以搜索引擎收录为补充入口；360 跳转链接需在浏览器打开看原文。

### 运行
```bash
pip install -r requirements.txt

# 全网检索 + 招标人尽调(前20条) + 生成 HTML 简报
python run_bid_crawler.py
python run_bid_crawler.py --queries 60 --limit 20   # 控制检索广度与尽调条数
python run_bid_crawler.py --no-analyze              # 只检索不分析（不耗 token）
python run_bid_crawler.py --date 2026-12-18         # 指定基准日期
```

产物：
- `output/招标代理业务机会_YYYY-MM-DD.html` — 深色科技风简报（机会 + 每条尽调八项）
- `bid_crawler/data/seen.json` — 按标题去重存档（已 gitignore）
- `bid_crawler/data/history/*.json` — 每日结构化台账

### 招标人尽调八项（分析核心）
1. 负责部门　2. 部门领导　3. 上级单位　4. 上级主管领导
5. 近一年为其服务的代理公司　6. 近一年招标项目　7. 中标金额　8. 分析数据

信息边界：仅公开渠道；未披露的领导/金额标注"公开渠道未披露·需核实"，严禁编造。分析模型默认 `deepseek-v4.1-flash-1214`（hy4 系列在长 system prompt 下返回空），可用 `BID_ANALYSIS_MODEL` 覆盖。

### 自动推送
WorkBuddy 自动化任务「辽宁招标代理业务机会情报·每日12点推送邮箱」（id d1b518ec）每日 12:00 运行本脚本，并将 HTML 简报发至 3290841@qq.com。文星能力档案：`bid_crawler/data/辽宁文星招投标代理有限公司_能力档案.md`。

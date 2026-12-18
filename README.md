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
检索业主公开**遴选/入围/比选/征集/入库/备选库招标代理机构**的公告或通知，全网全口径（政府/高校/医院/国企/事业单位/电力/航空/运输/燃气/能源/水利等），覆盖辽宁省及14地市。**只看近1个月**。对每条机会的**招标人（业主）做尽调八项**，信息必须可操作、附来源链接。

### 数据源（两级架构）
1. **官网直连种子库**（`bid_crawler/data/official_seed.json`，简报骨架）：由 WorkBuddy 内置全网深搜核实过的官方原发布网址公告，含一手事实（联系人/部门/电话/邮箱/金额/中选代理/截止）。质量最高。
2. **多引擎增量发现**（`sources/multi_engine.py`）：360移动 / 必应 / 搜狗移动 / 百度移动，解析真实URL、剔除收费聚合站（采招网/千里马/剑鱼/国信招投标等）、回溯官方源、按「业主+事项」归一化去重。

说明：纯程序抓搜索引擎会触发反爬限流（360/百度/搜狗高频返回验证码），故脚本仅作增量发现；谷歌国内SSL不可达、搜狐无搜索接口，全口径由自动化任务中的内置全网深搜补齐。瀑布式降级保证简报始终有官方源内容。

### 运行
```bash
pip install -r requirements.txt

# 种子库 + 多引擎增量 + 尽调(前N条) + 生成 HTML 简报
python run_bid_crawler.py
python run_bid_crawler.py --queries 40 --limit 10      # 控制检索广度与尽调条数
python run_bid_crawler.py --no-analyze                 # 只检索不分析（不耗 token）
python run_bid_crawler.py --date 2026-12-18            # 指定基准日期
```

产物：
- `output/招标代理业务机会_YYYY-MM-DD.html` — 深色科技风简报（机会 + 官网原发布网址 + 尽调八项 + 可操作建议 + 来源链接）
- `bid_crawler/data/official_seed.json` — 官网直连公告种子库（深搜核实，随仓库分发）
- `bid_crawler/data/seen.json` — 归一化去重存档（已 gitignore）
- `bid_crawler/data/history/*.json` — 每日结构化台账

### 招标人尽调八项（分析核心，强调可操作）
1. 负责部门　2. 部门领导　3. 上级单位　4. 上级主管领导
5. 近一年为其服务的代理公司　6. 近一年招标项目　7. 中标金额　8. 分析数据

第8项必须给出可操作动作：业务价值判断、关键时间窗口（报名/截止）、建议对接人与部门、切入策略与竞争态势——不是空话套话。每条尽调附来源链接。

信息边界：仅公开渠道；未披露的领导/金额标注"公开渠道未披露·需核实"，严禁编造。分析模型默认 `deepseek-v4.1-flash-1214`（hy4 系列在长 system prompt 下返回空），可用 `BID_ANALYSIS_MODEL` 覆盖。

### 自动推送
WorkBuddy 自动化任务「辽宁招标代理业务机会情报·每日12点推送邮箱」（id d1b518ec）每日 12:00 运行本脚本，并将 HTML 简报发至 3290841@qq.com。文星能力档案：`bid_crawler/data/辽宁文星招投标代理有限公司_能力档案.md`。

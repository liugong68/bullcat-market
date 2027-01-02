"""简报生成：深色科技风 HTML，五分区块 + 重点高亮 + 全链接可点击。

区块（按用户固定结构，不设「风险与合规提示」）：
 ① 今日新增情报清单（按官方源优先，含情报字段与尽调八项）
 ② 当前可切入的报名窗口（按紧急度排序）
 ③ 上期中标代理机构动态（状态变更单独标注）
 ④ 目标单位深度分析（隶属关系 + 近一年代理合作清单，全部附可点击链接）
 ⑤ 本期检索覆盖的维度与来源清单
"""

from __future__ import annotations

import html
import re
from datetime import date

from . import config
from .models import Notice

URL_RE = re.compile(r"(https?://[^\s<>【】\[\]；;，,。]+)")
DATE_RE = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})")


def _esc(s: str) -> str:
    return html.escape(str(s or ""))


def _rich(s: str) -> str:
    """转义后把文本中的 URL 自动转为可点击链接。"""
    escaped = _esc(s)
    def repl(m):
        u = m.group(1).rstrip(")）\"'")
        return f"<a href='{u}' target='_blank' style='color:#5fd0ff;text-decoration:none'>{u}</a>"
    return URL_RE.sub(repl, escaped)


def _link(url: str, label: str = "", max_len: int = 0) -> str:
    if not url or not url.startswith("http"):
        return _esc(label or "无有效网址")
    txt = label or url
    shown = txt if max_len <= 0 else txt[:max_len]
    return f"<a href='{_esc(url)}' target='_blank' style='color:#5fd0ff;text-decoration:none'>{_esc(shown)}</a>"


def _tag(text: str, cls: str = "") -> str:
    return f"<span class='tag {cls}'>{_esc(text)}</span>"


INLINE_TAG_RE = re.compile(r"<(body|td|li|p|h1|h2|h3|div|span)\b([^>]*)>", re.I)
NEUTRAL_DIV_CLASSES = {"wrap", "hero", "card", "hot", "official", "paid", "kpi", "kv",
                       "grid", "two", "sub", "muted", "empty", "foot"}
CLASS_COLORS = {"urg": "#ff8e9b", "hl": "#ffcf6e", "ok": "#7fe6b8",
                "t-new": "#6ee7ff", "t-hot": "#ff9aa5", "t-org": "#9bd0ff",
                "t-info": "#8de8c4", "t-warn": "#ffd98a", "t-red": "#ff9aa5",
                "kicker": "#49d4ff", "muted": "#a8c6e2"}


def _inline_email_colors(html_str: str) -> str:
    """邮件客户端兼容：为文本容器显式注入浅色字体，防止 QQ 邮箱等重置 body 继承色后深色背景黑字不可见。"""
    def repl(m):
        tag, attrs = m.group(1).lower(), m.group(2)
        cm = re.search(r"class\s*=\s*['\"]([^'\"]+)['\"]", attrs)
        cls = set(cm.group(1).split()) if cm else set()
        if tag == "div" and (not (cls & NEUTRAL_DIV_CLASSES) or "action" in cls):
            return m.group(0)
        if tag == "span" and not (cls & set(CLASS_COLORS)):
            return m.group(0)
        color = "#eef5ff"
        for k, v in CLASS_COLORS.items():
            if k in cls:
                color = v
                break
        else:
            if tag == "h1" or tag == "h2":
                color = "#f2f9ff"
            elif tag == "h3":
                color = "#7fe3ff"
            elif "sub" in cls or "muted" in cls or "empty" in cls:
                color = "#a8c6e2"
            elif "foot" in cls:
                color = "#9ab8d6"
            elif "kv" in cls:
                color = "#e2ecfa"
        if re.search(r"\bcolor\s*:", attrs, re.I):
            return m.group(0)
        if re.search(r"\bstyle\s*=", attrs, re.I):
            return re.sub(
                r"(style\s*=\s*['\"])([^'\"]*)(['\"])",
                lambda s: s.group(1) + s.group(2).rstrip(";") + f";color:{color}" + s.group(3),
                m.group(0), count=1, flags=re.I,
            )
        return f"<{tag}{attrs} style='color:{color}'>"

    out = INLINE_TAG_RE.sub(repl, html_str)
    # KPI 卡片内的数字与说明文字显式着色
    out = out.replace("<b>", "<b style='color:#49d4ff'>")
    out = re.sub(r"(<div class='kpi'[^>]*><b[^>]*>[^<]*</b>)<span>", r"\1<span style='color:#b4d2ee'>", out)
    out = re.sub(r"(<div class=\"kpi\"[^>]*><b[^>]*>[^<]*</b>)<span>", r"\1<span style='color:#b4d2ee'>", out)
    return out


def _extract_deadline(n: Notice) -> date | None:
    """从 key_dates / 正文提取最早的未来截止或开标日期。"""
    txt = (n.key_dates or "") + " " + (n.official_text or "")[:2000]
    ds = []
    for m in DATE_RE.finditer(txt):
        try:
            ds.append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            continue
    return min(ds) if ds else None


def _window_rows(notices: list[Notice]) -> list[tuple[date | None, Notice]]:
    rows = []
    for n in notices:
        if n.status == "新增" and n.is_core:
            rows.append((_extract_deadline(n), n))
    rows.sort(key=lambda x: (x[0] is None, x[0] or date.max, not n_urgent(x[1])))
    return rows


def n_urgent(n: Notice) -> bool:
    return bool(n.key_dates) or n.is_official


def build_report(notices: list[Notice], report_date: date,
                 sources: list[str], win_start: date, win_end: date,
                 coverage: dict | None = None,
                 portal_report: list[dict] | None = None) -> str:
    new_items = [n for n in notices if n.status == "新增" and n.is_core]
    status_items = [n for n in notices if n.status != "新增"]
    related = [n for n in notices if n.status == "新增" and not n.is_core]
    analyzed = sum(1 for n in notices if n.analyzed)
    official_cnt = sum(1 for n in notices if n.is_official)
    paid_cnt = sum(1 for n in notices if n.is_paid or n.needs_official_recheck)

    css = """
    body{margin:0;background:#070d18;color:#eef5ff;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.7;font-size:14px}
    body,div.wrap,div.hero,div.card,div.kpi,div.kv,div.foot,p,li,td,th,h1,h2,h3{color:#eef5ff}
    .wrap{max-width:1180px;margin:0 auto;padding:26px 22px 60px}
    .hero{background:linear-gradient(135deg,#0e1f3a 0%,#0a162b 55%,#102a42 100%);border:1px solid #1f4b73;border-radius:14px;padding:24px 28px;box-shadow:0 0 38px rgba(26,120,200,.14)}
    .kicker{color:#49d4ff;font-size:12px;letter-spacing:2px;font-weight:700}
    h1{margin:8px 0 6px;font-size:26px;color:#f2f9ff;letter-spacing:.5px}
    .sub{color:#a8c6e2;font-size:13px}
    .kpis{display:flex;flex-wrap:wrap;gap:12px;margin-top:18px}
    .kpi{background:rgba(15,42,72,.85);border:1px solid #225582;border-radius:10px;padding:10px 16px;min-width:140px}
    .kpi b{display:block;font-size:22px;color:#49d4ff}
    .kpi span{font-size:12px;color:#b4d2ee}
    h2{font-size:18px;color:#f2f9ff;margin:32px 0 12px;padding-left:12px;border-left:4px solid #2fd0ff;letter-spacing:.5px}
    h3{font-size:15px;color:#7fe3ff;margin:0 0 8px}
    .card{background:#0c1729;border:1px solid #1d3b5c;border-radius:12px;padding:18px 20px;margin-bottom:14px}
    .card.hot{border-color:#2c7fb8;box-shadow:inset 0 0 0 1px rgba(47,208,255,.12)}
    .card.official{border-left:4px solid #2fd0ff}
    .card.paid{border-left:4px solid #f0a94c}
    .tag{display:inline-block;font-size:11px;padding:2px 9px;border-radius:20px;margin:0 6px 6px 0;font-weight:700}
    .t-new{background:#0d4b66;color:#6ee7ff;border:1px solid #1b86ad}
    .t-org{background:#193a5e;color:#9bd0ff;border:1px solid #2b6399}
    .t-info{background:#1e3d35;color:#8de8c4;border:1px solid #2e6e5b}
    .t-warn{background:#4d3a14;color:#ffd98a;border:1px solid #8c6824}
    .t-red{background:#5c1d24;color:#ff9aa5;border:1px solid #9e3340}
    table{width:100%;border-collapse:collapse;margin:10px 0;font-size:13px}
    th,td{border:1px solid #1c3b5a;padding:8px 10px;text-align:left;vertical-align:top}
    th{background:#102840;color:#8fd8ff;font-weight:700;white-space:nowrap}
    td{background:#0a1424;color:#eef5ff}
    a{color:#5fd0ff;text-decoration:none;border-bottom:1px dotted #2b7ea8}
    a:hover{color:#a7ecff}
    .hl{color:#ffcf6e;font-weight:700}
    .urg{color:#ff8e9b;font-weight:700}
    .ok{color:#7fe6b8;font-weight:700}
    ul{margin:6px 0 6px 18px;padding:0}
    li{margin:5px 0;color:#eef5ff}
    .kv{font-size:13px;color:#e2ecfa;margin:4px 0}
    .kv b{color:#7fd8ff}
    .grid{display:grid;grid-template-columns:1fr 1fr;gap:6px 20px;margin:10px 0}
    .action{background:#0f2a1d;border:1px solid #166534;border-radius:8px;padding:12px;margin-top:10px;font-size:13px;color:#bbf7d0}
    .action b{color:#86efac}
    .muted{color:#a8c6e2;font-size:12px}
    .empty{color:#a8c6e2;font-size:14px;padding:10px 0}
    .two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
    @media(max-width:820px){.two{grid-template-columns:1fr}.grid{grid-template-columns:1fr}}
    .foot{margin-top:28px;padding-top:14px;border-top:1px solid #1b3754;color:#9ab8d6;font-size:12px}
    """

    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>辽宁招标代理业务机会情报 {report_date}</title><style>{css}</style></head><body><div class='wrap'>",
        "<div class='hero'><div class='kicker'>LIAONING AGENCY-SELECTION INTELLIGENCE</div>",
        f"<h1>辽宁招标代理业务机会情报 · {report_date}</h1>",
        f"<div class='sub'>检索窗口 {win_start} ~ {win_end} ｜ 口径：业主公开遴选/入围/比选/征集/框架协议/备选库招标代理机构（≠普通项目招标）｜ 服务对象：辽宁文星招投标代理有限公司</div>",
        "<div class='kpis'>",
        f"<div class='kpi'><b>{len(new_items)}</b><span>核心代理遴选新增</span></div>",
        f"<div class='kpi'><b>{len(status_items)}</b><span>状态变更 / 代理动态</span></div>",
        f"<div class='kpi'><b>{len(_window_rows(notices))}</b><span>可切入报名窗口</span></div>",
        f"<div class='kpi'><b>{official_cnt}/{paid_cnt}</b><span>官方源 / 聚合待复核</span></div>",
        f"<div class='kpi'><b>{analyzed}/{len(notices)}</b><span>已尽调 / 总条目</span></div>",
        "</div></div>",
    ]

    # ① 今日新增情报清单
    parts.append("<h2>① 今日新增情报清单（去重后 · 核心口径）</h2>")
    if not new_items:
        parts.append("<div class='empty'>本窗口内未检出核心代理机构遴选新增公告；请关注②报名窗口与③状态变更动态。</div>")
    for n in new_items:
        cls = "card hot official" if n.is_official else ("card hot paid" if n.is_paid else "card hot")
        parts.append(f"<div class='{cls}'>")
        parts.append(f"<h3>{_link(n.primary_url, n.title, 120)}</h3>")
        parts.append(
            _tag(n.publish_date.isoformat(), "t-new")
            + _tag(n.location, "t-org")
            + _tag(n.category, "t-info")
            + _tag(n.owner_type, "t-org")
            + (_tag("✓ 官方源", "t-info") if n.is_official else "")
            + (_tag("以官方源复核", "t-warn") if n.needs_official_recheck and not n.official_backtrack else "")
            + (_tag("已回溯官方源", "t-info") if n.official_backtrack else "")
        )
        parts.append(f"<div class='kv'><b>业主单位：</b>{_esc(n.owner_name or '待核实')}</div>")
        if n.primary_url:
            parts.append(f"<div class='kv'><b>原始公告链接：</b>{_link(n.primary_url, n.primary_url)}</div>")
        parts.append("<table>")
        rows = [
            ("遴选方式", n.select_method), ("服务期", n.service_period),
            ("上期/入围代理机构", n.incumbent_agents), ("经办部门与联系人", n.dept_contact),
            ("报名/开标时间", n.key_dates), ("关键资格门槛", n.qualification),
            ("切入要点", n.entry_point),
        ]
        for label, val in rows:
            if val:
                parts.append(f"<tr><th>{label}</th><td>{_rich(val)}</td></tr>")
        parts.append("</table>")
        if n.analyzed:
            parts.append("<div class='grid'>")
            for label, val in (
                ("1 负责部门", n.d1_dept), ("2 部门领导", n.d2_dept_leader),
                ("3 上级单位", n.d3_parent_org), ("4 上级主管领导", n.d4_parent_leader),
                ("5 近一年代理公司", n.d5_agents_1y), ("6 近一年招标项目", n.d6_projects_1y),
                ("7 中标金额", n.d7_amounts_1y),
            ):
                parts.append(f"<div class='kv'><b>{label}：</b>{_rich(val)}</div>")
            parts.append("</div>")
            parts.append(f"<div class='action'><b>8 相关分析（文星适配度）：</b>{_rich(n.d8_analysis)}</div>")
        if n.evidence:
            links = " ".join(_link(u, f"来源{i+1}") for i, u in enumerate(n.evidence[:10]))
            parts.append(f"<div class='kv' style='margin-top:8px'><b>溯源链接：</b>{links}</div>")
        parts.append("</div>")

    if related:
        parts.append("<div class='card'><h3>关联类线索（非核心代理遴选，不计入新增）</h3><ul>")
        for n in related:
            parts.append(f"<li>{_link(n.primary_url, n.title, 120)}（{n.publish_date}）</li>")
        parts.append("</ul></div>")

    # ② 当前可切入的报名窗口
    parts.append("<h2>② 当前可切入的报名窗口（按紧急度排序）</h2><div class='card'>")
    win_rows = _window_rows(notices)
    if not win_rows:
        parts.append("<div class='empty'>当前无可切入的报名窗口。</div>")
    else:
        parts.append("<table><tr><th>紧急度</th><th>关键节点</th><th>项目 / 业主</th><th>资质与动作</th></tr>")
        for ddl, n in win_rows:
            cls = "urg" if ddl and (ddl - report_date).days <= 3 else ""
            parts.append(
                f"<tr><td class='{cls}'>{'🔴 最紧' if ddl and (ddl - report_date).days <= 3 else '🟠 跟踪'}</td>"
                f"<td>{_esc(ddl.isoformat() if ddl else (n.key_dates or '见公告'))}</td>"
                f"<td>{_link(n.primary_url, n.title, 80)}</td>"
                f"<td>{_rich(n.qualification or n.entry_point or '核验备案后按公告要求递交')}</td></tr>"
            )
        parts.append("</table>")
    parts.append("</div>")

    # ③ 上期中标代理机构动态
    parts.append("<h2>③ 上期中标代理机构动态（状态变更单独标注）</h2><div class='card'>")
    if not status_items:
        parts.append("<div class='empty'>本窗口未检出结果/终止/废标/流标/二次招标等状态变更。</div>")
    else:
        parts.append("<ul>")
        for n in status_items:
            parts.append(
                f"<li><b>{_tag(n.status, 't-warn')} {_link(n.primary_url, n.title, 110)}</b>"
                f"（{n.publish_date}｜{n.location}）<div class='kv'>{_rich(n.snippet[:200])}</div>"
                + (f"<div class='kv'><b>入围/中选代理：</b>{_rich(n.incumbent_agents)}</div>" if n.incumbent_agents else "")
                + "</li>"
            )
        parts.append("</ul>")
    parts.append("</div>")

    # ④ 目标单位深度分析
    parts.append("<h2>④ 目标单位深度分析（隶属关系 + 近一年代理合作清单，均附溯源链接）</h2>")
    owners: dict[str, list[Notice]] = {}
    for n in notices:
        key = n.owner_name or n.title[:24]
        owners.setdefault(key, []).append(n)
    if not owners:
        parts.append("<div class='empty'>本窗口无目标单位。</div>")
    parts.append("<div class='two'>")
    for owner, items in owners.items():
        first = items[0]
        parts.append("<div class='card'>")
        parts.append(f"<h3>{_esc(owner)}</h3>")
        parts.append(
            _tag(first.owner_type, "t-org") + _tag(first.location, "t-info")
            + _tag(first.category, "t-info")
        )
        parts.append(f"<div class='kv'><b>① 隶属 / 主管部门与性质：</b>{_rich(first.d3_parent_org or '公告未披露·需核实')}</div>")
        parts.append(f"<div class='kv'><b>负责部门 / 领导：</b>{_rich(first.d1_dept or '公告未披露·需核实')}；"
                     f"{_rich(first.d2_dept_leader or '公告未披露·需核实')}；上级主管领导：{_rich(first.d4_parent_leader or '公告未披露·需核实')}</div>")
        parts.append("<div class='kv'><b>② 近一年代理合作清单：</b></div><ul>")
        agents = first.d5_agents_1y or first.incumbent_agents
        if agents and agents != "公告未披露·需核实":
            parts.append(f"<li>{_rich(agents)}</li>")
        else:
            parts.append("<li>公告未披露·需核实</li>")
        for it in items:
            parts.append(f"<li>{_link(it.primary_url, it.title, 110)}（{it.publish_date}）</li>")
        parts.append("</ul>")
        parts.append(f"<div class='kv'><b>近一年招标项目：</b>{_rich(first.d6_projects_1y or '公告未披露·需核实')}</div>")
        parts.append(f"<div class='kv'><b>中标金额：</b>{_rich(first.d7_amounts_1y or '公告未披露·需核实')}</div>")
        if first.evidence:
            parts.append("<div class='kv'><b>溯源：</b>" + " ".join(
                _link(u, f"来源{i+1}") for i, u in enumerate(first.evidence[:8])) + "</div>")
        parts.append("</div>")
    parts.append("</div>")

    # ⑤ 检索覆盖的维度与来源清单
    parts.append("<h2>⑤ 本期检索覆盖的维度与来源清单</h2><div class='card'>")
    cov = coverage or config.coverage_summary(config.build_query_specs(120))
    parts.append(f"<div class='kv'><b>检索矩阵：</b>{cov.get('total_queries', 0)} 条检索式 / 全量矩阵 {cov.get('full_matrix_size', 0)} 条；分层：" + "、".join(cov.get("layers", [])) + "</div>")
    parts.append(f"<div class='kv'><b>五类业主：</b>" + "、".join(cov.get("owner_types", [])) + ("（全覆盖）" if cov.get("owner_types_complete") else "（部分覆盖，需扩量）") + "</div>")
    parts.append(f"<div class='kv'><b>地域：</b>辽宁省 + {cov.get('cities_covered', 0)}/14 地市；<b>逐日：</b>{cov.get('daily_dates', 0)} 天；"
                 f"<b>类别：</b>{'、'.join(cov.get('categories', []))}；<b>状态词：</b>{'、'.join(cov.get('status_dims', []))}</div>")
    parts.append("<div class='kv'><b>官方交易平台：</b>" + "、".join(
        p["name"] for p in config.PLATFORMS["官方交易平台"]) + "</div>")
    parts.append("<div class='kv'><b>业主官网：</b>" + "、".join(
        p["name"] for p in config.PLATFORMS["业主官网"]) + "</div>")
    parts.append("<div class='kv'><b>垂直/聚合补漏（回溯官方源）：</b>" + "、".join(
        p["name"] for p in config.PLATFORMS["垂直/聚合补漏"]) + "</div>")
    parts.append("<div class='kv'><b>多引擎：</b>" + " / ".join(config.ENGINES.keys()) + "；按发布日逐日交叉检索，聚合源线索均标注「以官方源复核」。</div>")
    if portal_report:
        ok = sum(1 for r in portal_report if r.get("ok"))
        parts.append(f"<div class='kv'><b>平台直连有效性：</b>{ok}/{len(portal_report)} 个入口可连接；"
                     + "、".join(f"{r['name']}({r.get('note','')})" for r in portal_report if not r.get("ok")) + "</div>")
    parts.append("<div class='kv'><b>去重与质量校验：</b>按「业主+事项」归一化合并转载，官方源优先；"
                 "仅收录近7天窗口内、明文日期核实的辽宁公告；剔除跨省与项目层面中标/废标干扰；"
                 "未披露负责人或分管领导一律标注「公告未披露·需核实」。</div>")
    parts.append("</div>")

    parts.append(
        "<div class='foot'>辽宁文星招投标代理有限公司 · 市场情报助理自动生成 ｜ "
        "仅汇总公开信息用于合法市场竞争 ｜ 所有链接可点击溯源</div>"
    )
    parts.append("</div></body></html>")
    return _inline_email_colors("\n".join(parts))


def save_report(html_str: str, report_date: date) -> str:
    path = config.OUTPUT_DIR / f"招标代理业务机会_{report_date.isoformat()}.html"
    path.write_text(html_str, encoding="utf-8")
    return str(path)

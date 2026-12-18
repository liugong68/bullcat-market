"""简报生成：深色科技风 HTML，围绕"代理机构遴选机会 + 招标人尽调八项"。"""

import html
from datetime import date

from .models import Notice


def _esc(s: str) -> str:
    return html.escape(s or "")


def build_report(notices: list[Notice], report_date: date,
                 sources: list[str], win_start: date, win_end: date) -> str:
    analyzed = sum(1 for n in notices if n.analyzed)
    css = """
    body{margin:0;background:#0b1220;color:#e2e8f0;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.7}
    .wrap{max-width:1000px;margin:0 auto;padding:32px 24px 60px}
    h1{font-size:26px;margin:0 0 6px;color:#f8fafc}
    .meta{color:#94a3b8;font-size:13px;margin-bottom:28px}
    h2{font-size:18px;margin:36px 0 14px;padding-left:12px;border-left:3px solid #38bdf8;color:#f1f5f9}
    .card{background:#111c2e;border:1px solid #1e293b;border-radius:12px;padding:18px 20px;margin-bottom:16px}
    .card:hover{border-color:#38bdf8}
    .title{font-size:16px;font-weight:600;margin-bottom:6px}
    .title a{color:#7dd3fc;text-decoration:none}
    .owner{color:#fbbf24;font-size:14px;font-weight:600;margin-bottom:10px}
    .grid{display:grid;grid-template-columns:1fr 1fr;gap:6px 20px;margin-top:10px}
    .kv{font-size:13px;color:#cbd5e1}
    .kv b{color:#7dd3fc;font-weight:600}
    .full{grid-column:1/-1}
    .tag{display:inline-block;padding:2px 9px;border-radius:10px;background:#1e3a5f;color:#7dd3fc;font-size:12px;margin-right:6px}
    .empty{color:#64748b;font-size:14px;padding:12px 0}
    .foot{margin-top:40px;color:#64748b;font-size:12px;border-top:1px solid #1e293b;padding-top:16px}
    """

    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>辽宁招标代理业务机会情报 {report_date}</title><style>{css}</style></head><body><div class='wrap'>",
        f"<h1>辽宁招标代理业务机会情报 · {report_date}</h1>",
        f"<div class='meta'>检索窗口 {win_start} ~ {win_end}｜机会 {len(notices)} 条｜"
        f"已尽调 {analyzed} 条｜来源：{_esc('、'.join(sources))}</div>",
        "<div class='meta' style='color:#fbbf24'>检索口径：公开遴选/入围/比选/征集/入库招标代理机构的公告，"
        "政府机关与企业全口径；每条附招标人尽调八项。</div>",
    ]

    parts.append("<h2>① 招标代理机构遴选机会 + 招标人尽调</h2>")
    if not notices:
        parts.append("<div class='empty'>本窗口内未检索到代理机构遴选公告。</div>")
    for n in notices:
        parts.append("<div class='card'>")
        # 标题（360 跳转链接）
        link = n.url if n.url.startswith("http") else "#"
        parts.append(f"<div class='title'><a href='{_esc(link)}' target='_blank'>{_esc(n.title)}</a></div>")
        parts.append(
            f"<div><span class='tag'>{_esc(n.location)}</span>"
            f"<span class='tag'>{_esc(n.source)}</span>"
            f"<span class='tag'>{n.publish_date}</span></div>"
        )
        parts.append(f"<div class='owner'>招标人：{_esc(n.owner_name or '待核实')}</div>")
        if n.snippet:
            parts.append(f"<div class='kv'>{_esc(n.snippet[:180])}</div>")

        if n.analyzed:
            parts.append("<div class='grid'>")
            fields = [
                ("1 负责部门", n.d1_dept),
                ("2 部门领导", n.d2_dept_leader),
                ("3 上级单位", n.d3_parent_org),
                ("4 上级主管领导", n.d4_parent_leader),
                ("5 近一年代理公司", n.d5_agents_1y),
                ("6 近一年招标项目", n.d6_projects_1y),
                ("7 中标金额", n.d7_amounts_1y),
            ]
            for label, val in fields:
                parts.append(f"<div class='kv'><b>{label}：</b>{_esc(val)}</div>")
            parts.append(f"<div class='kv full'><b>8 分析数据：</b>{_esc(n.d8_analysis)}</div>")
            parts.append("</div>")
        else:
            parts.append("<div class='kv' style='color:#64748b'>尽调待补充（未进入分析批次）</div>")
        parts.append("</div>")

    parts.append("<h2>② 本期检索覆盖的来源</h2>")
    parts.append("<div class='card'>")
    for s in sources:
        parts.append(f"<div class='kv'>• {_esc(s)}</div>")
    parts.append("<div class='kv' style='color:#94a3b8'>说明：全网搜索引擎多关键词矩阵检索（地域×业主类型×遴选动作），"
                 "命中后按公告体裁与业主特征清洗去重。360跳转链接需在浏览器打开查看原文。</div>")
    parts.append("</div>")

    parts.append(
        "<div class='foot'>本简报由 bullcat-market/bid_crawler 自动生成。"
        "信息仅来自公开渠道用于合法市场竞争；未披露的领导/金额已标注需核实，未作编造。"
        "每天 12:00 自动推送。</div>"
    )
    parts.append("</div></body></html>")
    return "\n".join(parts)


def save_report(html_str: str, report_date: date) -> str:
    from . import config
    path = config.OUTPUT_DIR / f"招标代理业务机会_{report_date.isoformat()}.html"
    path.write_text(html_str, encoding="utf-8")
    return str(path)

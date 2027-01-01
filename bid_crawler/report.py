"""简报生成：深色科技风 HTML，围绕"代理机构遴选机会 + 招标人尽调八项 + 可操作建议"。"""

import html
import re
from datetime import date

from .models import Notice


def _esc(s: str) -> str:
    return html.escape(str(s or ""))


def _link(url: str, label: str = "", max_len: int = 60) -> str:
    """生成可点击链接（官方原发布网址）。"""
    if not url or not url.startswith("http"):
        return _esc(label or "无有效网址")
    txt = label or url
    shown = txt if max_len <= 0 else txt[:max_len]
    return f"<a href='{_esc(url)}' target='_blank' style='color:#7dd3fc;text-decoration:none'>{_esc(shown)}</a>"


def build_report(notices: list[Notice], report_date: date,
                 sources: list[str], win_start: date, win_end: date) -> str:
    analyzed = sum(1 for n in notices if n.analyzed)
    official_cnt = sum(1 for n in notices if n.is_official)
    paid_cnt = sum(1 for n in notices if n.is_paid)
    css = """
    body{margin:0;background:#0b1220;color:#e2e8f0;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.7}
    .wrap{max-width:1060px;margin:0 auto;padding:32px 24px 60px}
    h1{font-size:26px;margin:0 0 6px;color:#f8fafc}
    .meta{color:#94a3b8;font-size:13px;margin-bottom:20px}
    h2{font-size:18px;margin:34px 0 14px;padding-left:12px;border-left:3px solid #38bdf8;color:#f1f5f9}
    .card{background:#111c2e;border:1px solid #1e293b;border-radius:12px;padding:18px 20px;margin-bottom:16px}
    .card.official{border-left:4px solid #22c55e}
    .card.paid{border-left:4px solid #f59e0b}
    .title{font-size:16px;font-weight:600;margin-bottom:6px}
    .owner{color:#fbbf24;font-size:14px;font-weight:600;margin:6px 0}
    .grid{display:grid;grid-template-columns:1fr 1fr;gap:6px 20px;margin-top:10px}
    .kv{font-size:13px;color:#cbd5e1;margin:3px 0}
    .kv b{color:#7dd3fc;font-weight:600}
    .full{grid-column:1/-1}
    .tag{display:inline-block;padding:2px 9px;border-radius:10px;background:#1e3a5f;color:#7dd3fc;font-size:12px;margin-right:6px}
    .tag.green{background:#14532d;color:#86efac}
    .tag.amber{background:#78350f;color:#fcd34d}
    .action{background:#0f2a1d;border:1px solid #166534;border-radius:8px;padding:12px;margin-top:12px;font-size:13px;color:#bbf7d0}
    .action b{color:#86efac}
    .src{font-size:12px;color:#64748b;margin-top:8px;word-break:break-all}
    .empty{color:#64748b;font-size:14px;padding:12px 0}
    .foot{margin-top:40px;color:#64748b;font-size:12px;border-top:1px solid #1e293b;padding-top:16px}
    """

    parts = [
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>辽宁招标代理业务机会情报 {report_date}</title><style>{css}</style></head><body><div class='wrap'>",
        f"<h1>辽宁招标代理业务机会情报 · {report_date}</h1>",
        f"<div class='meta'>检索窗口 {win_start} ~ {win_end}（近1个月）｜机会 {len(notices)} 条｜"
        f"已尽调 {analyzed} 条｜官方源 {official_cnt} 条｜收费站线索 {paid_cnt} 条</div>",
        "<div class='meta' style='color:#fbbf24'>检索口径：公开遴选/入围/比选/征集/入库招标代理机构的公告，"
        "多引擎全口径（政府/高校/医院/国企/事业单位/电力/能源/水利等），每条附原发布网址与可操作尽调。</div>",
    ]

    parts.append("<h2>① 招标代理机构遴选机会 + 招标人尽调（按官方源优先排序）</h2>")
    if not notices:
        parts.append("<div class='empty'>本窗口内未检索到代理机构遴选公告。</div>")
    for n in notices:
        cls = "card official" if n.is_official else ("card paid" if n.is_paid else "card")
        parts.append(f"<div class='{cls}'>")
        # 标题：优先链接回溯/官方源，其余链接原始URL
        link_url = n.official_backtrack or n.url
        parts.append(f"<div class='title'>{_link(link_url, n.title, 120)}</div>")
        tags = [f"<span class='tag'>{_esc(n.location)}</span>", f"<span class='tag'>{n.publish_date}</span>"]
        if n.is_official:
            tags.append("<span class='tag green'>✓ 官方源</span>")
        elif n.is_paid:
            tags.append("<span class='tag amber'>⚠ 收费聚合站·请人工核实</span>"
                        if not n.official_backtrack else
                        "<span class='tag amber'>⚠ 收费站线索·已回溯</span>")
        parts.append("<div>" + "".join(tags) + "</div>")
        parts.append(f"<div class='owner'>招标人：{_esc(n.owner_name or '待核实')}</div>")
        # 原发布网址
        disp_url = n.official_backtrack or (n.url if n.is_official else "")
        if disp_url:
            parts.append(f"<div class='kv'><b>原发布网址：</b>{_link(disp_url, disp_url, 0)}</div>")
        elif n.is_paid:
            parts.append(f"<div class='kv' style='color:#fcd34d'><b>收费聚合站：</b>{_esc(n.raw_domain)}"
                         "（未找到官方源，请人工核实）</div>")
        if n.snippet:
            parts.append(f"<div class='kv'>{_esc(n.snippet[:170])}</div>")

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
            parts.append("</div>")
            # 可操作建议单独高亮
            parts.append(f"<div class='action'><b>8 可操作建议：</b>{_esc(n.d8_analysis)}</div>")
            # 来源链接
            if n.evidence:
                links = " ".join(f"<a href='{_esc(u)}' target='_blank' style='color:#7dd3fc'>来源{i+1}</a>"
                                 for i, u in enumerate(n.evidence[:8]))
                parts.append(f"<div class='kv' style='margin-top:8px'><b>尽调来源：</b>{links}</div>")
        else:
            parts.append("<div class='kv' style='color:#64748b'>尽调待补充（未进入分析批次）</div>")
        parts.append("</div>")

    parts.append("<h2>② 检索口径与来源质量</h2>")
    parts.append("<div class='card'>")
    parts.append("<div class='kv'>• 多引擎：360搜索 / 必应 / 搜狗移动(腾讯系) / 百度移动；自动化任务另调用内置全网深搜补充全口径。</div>")
    parts.append("<div class='kv'>• 行业覆盖：政府机关、高校、医院、国企、事业单位、电力、航空、运输、燃气、能源、水利等潜在招标人。</div>")
    parts.append("<div class='kv'>• 收费站处理：采招网/千里马/剑鱼/国信招投标等聚合站已剔除，优先回溯 gov.cn/edu.cn/公共资源交易等官方源。</div>")
    parts.append("<div class='kv'>• 去重：按「业主+事项」归一化，跨引擎/跨转载合并；时间窗近1个月。</div>")
    parts.append("</div>")

    parts.append(
        "<div class='foot'>本简报由 bullcat-market/bid_crawler 自动生成。"
        "信息仅来自公开渠道用于合法市场竞争；未披露的领导/金额已标注需核实，未作编造。"
        "每条尽调附来源链接，供总经理决策与核对。每天 12:00 自动推送。</div>"
    )
    parts.append("</div></body></html>")
    return "\n".join(parts)


def save_report(html_str: str, report_date: date) -> str:
    from . import config
    path = config.OUTPUT_DIR / f"招标代理业务机会_{report_date.isoformat()}.html"
    path.write_text(html_str, encoding="utf-8")
    return str(path)

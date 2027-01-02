"""发送当日 HTML 简报（GitHub Actions 云端用，QQ 邮箱 SMTP）。

设计原则（2027-01-02 修订）：发信与检索/存档解耦。
- 差量规则：与前一日简报正文一致时跳过发送（不重复推送旧内容）。
- 容错降级：SMTP 登录/连接失败不阻断 workflow，简报另存为
  output/待发邮件_YYYY-MM-DD.html 随仓库存档，由 Agent Mail 自动化兜底发信。

环境变量：
    SMTP_HOST / SMTP_PORT  默认 smtp.qq.com / 465（SSL）
    SMTP_USER              发件邮箱（须先在 QQ 邮箱开启 SMTP 服务并生成授权码）
    SMTP_PASS              SMTP 授权码（不是 QQ 登录密码）
    MAIL_TO                收件人，默认 3290841@qq.com
"""

import hashlib
import os
import re
import smtplib
import sys
import time
from datetime import date, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
DEFAULT_TO = "3290841@qq.com"


def find_report(today: date) -> Path | None:
    p = OUT / f"招标代理业务机会_{today.isoformat()}.html"
    if p.exists():
        return p
    cands = sorted(OUT.glob("招标代理业务机会_*.html"))
    return cands[-1] if cands else None


def _fingerprint(html: str) -> str:
    """忽略日期字面量后的正文指纹，用于判定与前一日内容是否一致。"""
    norm = re.sub(r"20\d{2}-\d{2}-\d{2}", "<DATE>", html)
    norm = re.sub(r"\s+", " ", norm)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def unchanged_from_previous(p: Path, today: date) -> bool:
    cur = _fingerprint(p.read_text(encoding="utf-8"))
    for back in range(1, 8):
        prev = OUT / f"招标代理业务机会_{(today - timedelta(days=back)).isoformat()}.html"
        if prev.exists() and prev != p:
            if _fingerprint(prev.read_text(encoding="utf-8")) == cur:
                return True
    return False


def save_fallback(p: Path, today: date, reason: str) -> None:
    dst = OUT / f"待发邮件_{today.isoformat()}.html"
    dst.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"::warning::SMTP 发送失败（{reason}），已降级存档 {dst.name}；"
          "邮件由 Agent Mail 自动化通道兜底推送，本次 workflow 不中断。")


def main() -> None:
    today = date.today()
    p = find_report(today)
    if p is None:
        print("::warning::未找到任何简报 HTML，跳过 SMTP 发送。")
        return

    if unchanged_from_previous(p, today):
        print(f"与前一日简报正文一致，按差量推送规则跳过发送（{p.name}）。")
        return

    host = os.environ.get("SMTP_HOST", "smtp.qq.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    user = os.environ.get("SMTP_USER", "")
    pwd = os.environ.get("SMTP_PASS", "")
    to = os.environ.get("MAIL_TO", DEFAULT_TO)
    if not user or not pwd:
        save_fallback(p, today, "缺少 SMTP_USER / SMTP_PASS")
        return

    html = p.read_text(encoding="utf-8")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"【招标代理业务机会】辽宁每日情报 {today.isoformat()}"
    msg["From"] = user
    msg["To"] = to
    msg.attach(MIMEText(html, "html", "utf-8"))

    for attempt in range(1, 3):
        try:
            with smtplib.SMTP_SSL(host, port, timeout=20) as s:
                s.login(user, pwd)
                s.sendmail(user, [to], msg.as_string())
            print(f"邮件已发送: {msg['Subject']} -> {to}（简报 {p.name}）")
            return
        except Exception as exc:
            print(f"SMTP 第 {attempt} 次尝试失败：{type(exc).__name__}: {exc}")
            if attempt < 2:
                time.sleep(2)
    save_fallback(p, today, "QQ 邮箱 SMTP 连接/登录被拒")


if __name__ == "__main__":
    main()

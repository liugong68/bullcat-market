"""SMTP 发送当日 HTML 简报（GitHub Actions 云端用，QQ 邮箱 SMTP）。

环境变量：
    SMTP_HOST / SMTP_PORT  默认 smtp.qq.com / 465（SSL）
    SMTP_USER              发件邮箱（须先在 QQ 邮箱开启 SMTP 服务并生成授权码）
    SMTP_PASS              SMTP 授权码（不是 QQ 登录密码）
    MAIL_TO                收件人，默认 3290841@qq.com
"""

import os
import smtplib
import sys
from datetime import date
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TO = "3290841@qq.com"


def find_report() -> Path:
    today = date.today().isoformat()
    p = ROOT / "output" / f"招标代理业务机会_{today}.html"
    if p.exists():
        return p
    cands = sorted((ROOT / "output").glob("招标代理业务机会_*.html"))
    if not cands:
        sys.exit("未找到任何简报 HTML")
    return cands[-1]


def main() -> None:
    host = os.environ.get("SMTP_HOST", "smtp.qq.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    user = os.environ.get("SMTP_USER", "")
    pwd = os.environ.get("SMTP_PASS", "")
    to = os.environ.get("MAIL_TO", DEFAULT_TO)
    if not user or not pwd:
        sys.exit("缺少 SMTP_USER / SMTP_PASS（仓库 Secrets 中配置）")

    p = find_report()
    html = p.read_text(encoding="utf-8")
    today = date.today().isoformat()

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"【招标代理业务机会】辽宁每日情报 {today}"
    msg["From"] = user
    msg["To"] = to
    msg.attach(MIMEText(html, "html", "utf-8"))

    with smtplib.SMTP_SSL(host, port, timeout=60) as s:
        s.login(user, pwd)
        s.sendmail(user, [to], msg.as_string())
    print(f"邮件已发送: {msg['Subject']} -> {to}（简报 {p.name}）")


if __name__ == "__main__":
    main()

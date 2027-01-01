#!/usr/bin/env bash
# 每日情报同步到 GitHub（PAT 从 macOS 钥匙串读取，不落明文、不进仓库）
set -euo pipefail
cd "$(dirname "$0")"

PAT="$(security find-generic-password -s 'bullcat-market-github' -a 'liugong68' -w)"
AUTH="$(printf 'liugong68:%s' "$PAT" | base64)"

# 注意：.github/workflows/ 由 GitHub 连接器/App 令牌管理（本机 PAT 无 workflow scope），
# 此处仅对已存在且未跟踪/已变更的普通文件做提交，缺失路径自动跳过。
for _p in .gitignore README.md requirements.txt run_bid_crawler.py push_github.sh tokenhub examples bid_crawler output .github scripts; do
  [ -e "$_p" ] && git add "$_p"
done
if ! git diff --cached --quiet; then
  git commit -q -m "Daily intelligence sync $(date +%Y-%m-%d)"
fi
PENDING="$(git rev-list --count origin/main..main 2>/dev/null || echo 0)"
if [ "$PENDING" -eq 0 ]; then
  echo "GitHub 同步：无新增变更"
  exit 0
fi
git -c http.extraheader="AUTHORIZATION: basic $AUTH" push -q origin main
echo "GitHub 同步完成：$(git rev-parse --short HEAD)"

#!/usr/bin/env bash
# 本機排程更新：產生資料 → commit → push（push 會觸發 GitHub Actions 建置與部署）
# crontab 範例見 CLAUDE.md「自動更新」
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."

# 同時只跑一個（上一輪還沒跑完就跳過）
exec 9>"${TMPDIR:-/tmp}/taiex-update.lock"
flock -n 9 || exit 0

git pull --rebase --autostash
uv run python scripts/generate_static.py
git add docs/data/ cache/
git diff --staged --quiet && exit 0
git commit -m "chore: update static data"
git push

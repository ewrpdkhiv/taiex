#!/usr/bin/env bash
# 本機排程更新：產生資料 → commit → push（push 會觸發 GitHub Actions 建置與部署）
# 在獨立的 clone 裡跑，只用已推上 origin 的程式，開發目錄裡沒 commit 的改動不會影響發布
# crontab 範例見 CLAUDE.md「自動更新」
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
src="$(cd "$(dirname "$0")/.." && pwd)"
dir="$HOME/.local/share/taiex-publish"
log="$HOME/.local/state/taiex-update.log"

# 同時只跑一個（上一輪還沒跑完就跳過）
exec 9>"${TMPDIR:-/tmp}/taiex-update.lock"
flock -n 9 || exit 0

mkdir -p "$(dirname "$log")" "$(dirname "$dir")"
exec > >(tee -a "$log") 2>&1
echo "=== $(date '+%F %T') ==="
# 失敗時跳桌面通知（cron 沒有 DBUS 位址，要自己指定）
trap 's=$?; [ $s -eq 0 ] || DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus" notify-send "TAIEX 資料更新失敗" "詳見 $log" || true' EXIT

if [ ! -d "$dir/.git" ]; then
  git clone "$(git -C "$src" remote get-url origin)" "$dir"
  # 開發目錄若有只設在 repo 層的作者資訊，一併帶過去
  for key in user.name user.email; do
    if value="$(git -C "$src" config --local "$key")"; then git -C "$dir" config "$key" "$value"; fi
  done
fi
cd "$dir"
git pull --rebase --autostash

# 三份資料各自獨立：部分失敗仍推送成功的部分，最後再回報失敗
status=0
uv run python scripts/generate_static.py || status=$?
git add docs/data/ cache/
if ! git diff --staged --quiet; then
  git commit -m "chore: update static data"
  git push
fi
exit $status

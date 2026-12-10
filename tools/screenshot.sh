#!/usr/bin/env bash
# Снимает страницу из собранного out/ в двух размерах.
# Запуск: bash tools/screenshot.sh /articles/<slug>/
# Снимки: regru/shots/desktop.png и regru/shots/mobile.png
set -euo pipefail
cd "$(dirname "$0")/.."

page="${1:-/}"
chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
[ -x "$chrome" ] || { echo "ОШИБКА: не найден Google Chrome"; exit 1; }
[ -f out/index.html ] || { echo "ОШИБКА: сначала выполните bash tools/make_regru_zip.sh"; exit 1; }

mkdir -p regru/shots
python3 -m http.server 4173 --directory out >/dev/null 2>&1 &
server=$!
profile="$(mktemp -d)"  # отдельный профиль: не мешает открытому браузеру владельца
trap 'kill "$server" 2>/dev/null || true' EXIT
sleep 1

shot() {
  "$chrome" --headless=new --disable-gpu --hide-scrollbars --user-data-dir="$profile" \
    --window-size="$2,2400" --screenshot="$PWD/regru/shots/$1.png" "http://localhost:4173$page" >/dev/null 2>&1
  [ -s "regru/shots/$1.png" ] || { echo "ОШИБКА: снимок $1 не создан"; exit 1; }
  echo "Снимок: $PWD/regru/shots/$1.png"
}
shot desktop 1280
shot mobile 390

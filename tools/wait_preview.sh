#!/usr/bin/env bash
# Ждёт сборку превью для последнего коммита и проверяет страницу.
# Запуск: bash tools/wait_preview.sh /articles/<slug>/
set -euo pipefail
cd "$(dirname "$0")/.."

page="${1:-/}"
repo="npopko55-cmd/info-forvard-site"
commit="$(git rev-parse HEAD)"
run=""
for _ in $(seq 1 24); do
  run="$(gh run list -R "$repo" --commit "$commit" --limit 1 --json databaseId -q '.[0].databaseId' 2>/dev/null || true)"
  [ -n "$run" ] && break
  sleep 5
done
[ -n "$run" ] || { echo "ОШИБКА: сборка превью для коммита не найдена. Коммит отправлен на GitHub?"; exit 1; }
gh run watch -R "$repo" "$run" --exit-status >/dev/null || { echo "ОШИБКА: сборка превью упала: https://github.com/$repo/actions/runs/$run"; exit 1; }
url="https://npopko55-cmd.github.io/info-forvard-site$page"
echo "Превью: $url (ответ сервера: $(curl -s -o /dev/null -m 20 -w '%{http_code}' "$url"))"

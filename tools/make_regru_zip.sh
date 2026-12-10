#!/usr/bin/env bash
# Собирает боевой сайт, проверяет его и делает zip для reg.ru.
# Запуск: bash tools/make_regru_zip.sh
set -euo pipefail
cd "$(dirname "$0")/.."

unset NEXT_PUBLIC_BASE_PATH  # задаётся только для превью, боевой сайт живёт в корне домена
command -v bun >/dev/null || { echo "ОШИБКА: не найден bun"; exit 1; }
[ -d node_modules ] || bun install --frozen-lockfile

bun run build
python3 tools/check_site.py

mkdir -p regru
stamp="info-forvard-regru-$(date +%Y-%m-%d)"
archive="$PWD/regru/$stamp.zip"
number=2
while [ -e "$archive" ]; do
  archive="$PWD/regru/$stamp-$number.zip"
  number=$((number + 1))
done
(cd out && zip -rq "$archive" . -x '.DS_Store' '*/.DS_Store')
unzip -tq "$archive" >/dev/null

echo "ZIP: $archive ($(du -h "$archive" | cut -f1 | tr -d ' '))"
copy="${REGRU_COPY_DIR:-$HOME/Downloads}/$(basename "$archive")"
if [ ! -e "$copy" ] && cp "$archive" "$copy" 2>/dev/null; then
  echo "Копия в Загрузках: $copy"
else
  echo "В Загрузки не скопировано (нет доступа или файл уже есть): используйте путь ZIP выше."
fi

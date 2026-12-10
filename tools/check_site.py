#!/usr/bin/env python3
"""Проверяет собранный сайт в out/ перед заливкой на reg.ru. Запуск: python3 tools/check_site.py"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
REQUIRED = ["index.html", "404.html", "privacy/index.html", "audit/index.html", "forensic/index.html",
            "buhuchet/index.html", "articles/index.html"]


def load_articles():
    code = 'import { articles } from "./src/lib/articles.ts"; console.log(JSON.stringify(articles))'
    return json.loads(subprocess.check_output(["bun", "-e", code], cwd=ROOT, text=True))


def visible(path):
    return re.sub(r"<script.*?</script>", "", path.read_text(encoding="utf-8"), flags=re.S)


def main():
    errors = []
    for page in REQUIRED:
        if not (OUT / page).is_file():
            errors.append(f"нет страницы out/{page}")
    if errors:
        sys.exit("ОШИБКА: " + "; ".join(errors))

    home, listing = (OUT / "index.html").read_text(), (OUT / "articles/index.html").read_text()
    if "/info-forvard-site/" in home:
        errors.append("сборка сделана для превью (NEXT_PUBLIC_BASE_PATH), в reg.ru такую заливать нельзя")
    robots = OUT / "robots.txt"
    if robots.exists() and re.search(r"Disallow:\s*/\s*$", robots.read_text(), re.M):
        errors.append("out/robots.txt закрывает сайт от поисковиков")

    articles = load_articles()
    for index, article in enumerate(articles):
        slug = article["slug"]
        page = OUT / "articles" / slug / "index.html"
        if not (ROOT / "src/app/articles" / slug / "page.tsx").is_file():
            errors.append(f"{slug}: нет src/app/articles/{slug}/page.tsx")
        if not page.is_file():
            errors.append(f"{slug}: страница не собралась")
            continue
        html = visible(page)
        for bad, name in (("**", "сырые звёздочки"), ("](http", "сырая разметка ссылки"), ("file://", "ссылка на файл автора")):
            if bad in html:
                errors.append(f"{slug}: на странице {name}")
        if re.search(r"[　-鿿]", html):
            errors.append(f"{slug}: на странице иероглифы")
        cover = article.get("cover")
        if cover and not (ROOT / "public" / cover["src"].lstrip("/")).is_file():
            errors.append(f"{slug}: нет файла обложки {cover['src']}")
        if f"/articles/{slug}/" not in listing:
            errors.append(f"{slug}: нет в списке статей")
        if index < 3 and f"/articles/{slug}/" not in home:
            errors.append(f"{slug}: нет на главной среди трёх свежих")
    dates = [a["date"] for a in articles]
    if dates != sorted(dates, reverse=True):
        errors.append("статьи в массиве articles идут не от новой к старой")

    if errors:
        print("ПРОВЕРКА НЕ ПРОЙДЕНА:")
        for error in errors:
            print(f"  - {error}")
        sys.exit(1)
    print(f"Проверка пройдена: страниц {len(REQUIRED)}, статей {len(articles)}.")


if __name__ == "__main__":
    main()

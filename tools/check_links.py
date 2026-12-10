#!/usr/bin/env python3
"""Открывает все внешние ссылки статьи.

Запуск: python3 tools/check_links.py статья.docx   (до импорта)
       python3 tools/check_links.py <slug>        (статья уже на сайте)

OK           страница открылась; смотрите на заголовок, тот ли это документ
БИТАЯ        ошибка 4xx или страница с текстом об ошибке 404: ссылку снять, реквизиты оставить
НЕДОСТУПНО   сайт не ответил из этой сети: это НЕ значит, что ссылка плохая
Код выхода 1, если есть битые ссылки.
"""
import html
from http.client import HTTPException
import json
import re
import ssl
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from check_site import load_articles
from docx2md import read_docx

AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"
SOFT_404 = re.compile(r"^(ошибка|error|404)\b|(ошибка|error) 404|404 not found|страница не найдена|page not found", re.I)


def fetch(url):
    parts = urlsplit(url)
    safe = urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe="/%:@"), quote(parts.query, safe="=&%+"), parts.fragment))
    request = Request(safe, headers={"User-Agent": AGENT, "Accept-Language": "ru"})
    context = ssl._create_unverified_context()  # у госсайтов российские сертификаты; важен только ответ
    with urlopen(request, timeout=25, context=context) as response:
        raw = response.read(400_000)
        charset = response.headers.get_content_charset() or "utf-8"
    found = re.search(rb"charset=[\"']?([\w-]+)", raw[:3000])
    if found:
        charset = found.group(1).decode("ascii", "ignore")
    text = raw.decode(charset, "replace")
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    return html.unescape(re.sub(r"\s+", " ", title.group(1))).strip()[:90] if title else ""


def main():
    source = sys.argv[1]
    if source.endswith(".docx"):
        doc = read_docx(source)
        data = json.dumps([doc["paragraphs"], doc["tables"]], ensure_ascii=False)
        file_links = re.findall(r"\]\((file:[^)]+)\)", data)
        for link in file_links:
            print(f"БИТАЯ      {link}\n           ссылка на файл на компьютере автора")
    else:
        article = next((a for a in load_articles() if a["slug"] == source), None)
        if article is None:
            sys.exit(f"Статьи {source} нет в src/lib/articles.ts")
        data, file_links = json.dumps(article, ensure_ascii=False), []
    urls = list(dict.fromkeys(re.findall(r"\]\((https?://[^)\s]+)\)", data)))
    dead, unreachable = len(file_links), 0
    for url in urls:
        try:
            title = fetch(url)
            if SOFT_404.search(title):
                dead += 1
                print(f"БИТАЯ      {url}\n           заголовок страницы: {title}")
            else:
                print(f"OK         {url}\n           {title}")
        except HTTPError as error:
            if error.code in (404, 410):
                dead += 1
                print(f"БИТАЯ      {url}\n           ошибка {error.code}")
            else:  # 403, 429, 5xx, петля редиректов: сайт живой, просто не пустил скрипт
                unreachable += 1
                print(f"НЕДОСТУПНО {url}\n           сервер ответил {error.code}")
        except (URLError, OSError, ValueError, HTTPException) as error:
            unreachable += 1
            print(f"НЕДОСТУПНО {url}\n           {getattr(error, 'reason', error)}")
    print(f"\nВсего {len(urls)}: битых {dead}, недоступных {unreachable}.")
    sys.exit(1 if dead else 0)


if __name__ == "__main__":
    main()

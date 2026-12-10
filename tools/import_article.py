#!/usr/bin/env python3
"""Импорт статьи из docx в src/lib/articles.ts без перепечатки текста.

Текст берётся из docx по номерам абзацев. План (JSON) задаёт только структуру и служебные
поля, поэтому исказить текст автора нельзя: менять его могут лишь явные пункты "fixes".

Запуск:
  python3 tools/import_article.py статья.docx план.json --dry-run   # только отчёт
  python3 tools/import_article.py статья.docx план.json             # записать в проект

Поля плана (примеры: tools/examples/*.plan.json):
  slug, date ("2026-11-02"), cardTitle, excerpt, meta{title, description}, cta{title, text}
  title, lead        номера абзацев заголовка и лида (по умолчанию 1 и 2)
  cover              {image: "word/media/image1.jpeg", alt: "...", crop_top: 0.3}, необязательно
  fixes              [{para, from, to}] или [{table, from, to}]: правки опечаток, "from" ровно один раз
  remove_links       адреса битых ссылок: ссылка снимается, текст остаётся
  splits             [{para, before: ["...", "..."]}]: резать склеенный абзац перед этими словами,
                     части получают номера "20.1", "20.2"...
  skip               [номера]: абзацы, которых не должно быть в статье (например, подпись к таблице)
  blocks             список блоков по порядку:
    {"p": 3}  {"h2": 5}  {"h3": 7}  {"quote": 8}  {"ul": [13, 14]}  {"ol": [15, 16]}
    {"table": 1, "layout": "plain", "caption": "Таблица №1. ..."}
  Дополнительно у p, quote, ul, ol:
    "bold_label": true        выделить начало до первого двоеточия
    "bold_sentence": true     выделить первое предложение
    "bold_phrases": ["..."]   выделить точные фразы (внутри фразы не должно быть ссылки)
"""
import argparse
import io
import json
import re
import sys
from datetime import date as Date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from docx2md import read_docx

ROOT = Path(__file__).resolve().parents[1]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
          "сентября", "октября", "ноября", "декабря"]
LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
UNITS = r"млн|млрд|тыс|руб\.|рублей|дня|дней|чел\.|процент|г\.|%|AMD|USD|EUR|\$"
SUSPECTS = [
    (r"\s-\s", "дефис вместо тире"),
    (r"(млн|млрд)\.", "точка после млн/млрд"),
    (r"[а-яё]\.[А-ЯЁ]", "нет пробела после точки"),
    (r"\s[,;:.](?!\.)", "пробел перед знаком препинания"),
    (r"\.\.(?!\.)", "две точки"),
    (r"[а-яё]{3}[А-ЯЁ][а-яё]", "слипшиеся слова"),
]


def fail(message):
    sys.exit(f"ОШИБКА: {message}")


def clean_url(url):
    parts = urlsplit(url)
    query = urlencode([
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"ysclid", "yclid", "etext"}
    ])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def typography(text):
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace(") )", "))").replace(" )", ")").replace("( ", "(")
    text = re.sub(r"(?<=\d) (?=\d{3}(?:\D|$))", " ", text)
    return re.sub(rf"(?<=\d) (?={UNITS})", " ", text)


def clean_links(text):
    return LINK.sub(lambda m: f"[{m.group(1)}]({clean_url(m.group(2))})", text)


def plural_minutes(n):
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} минута"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} минуты"
    return f"{n} минут"


def decorate(text, block, where):
    if block.get("bold_label"):
        head, sep, rest = text.partition(": ")
        if not sep:
            fail(f"{where}: нет двоеточия для bold_label")
        text = f"**{head}:** {rest}"
    if block.get("bold_sentence"):
        head, sep, rest = text.partition(". ")
        if not sep:
            fail(f"{where}: нет конца предложения для bold_sentence")
        text = f"**{head}.** {rest}"
    for phrase in block.get("bold_phrases", []):
        phrase = typography(phrase)
        if text.count(phrase) != 1:
            fail(f"{where}: фраза «{phrase}» встречается {text.count(phrase)} раз, нужно ровно 1")
        text = text.replace(phrase, f"**{phrase}**")
    if re.search(r"\*\*[^*]*\]\([^*]*\*\*", text):
        fail(f"{where}: жирное выделение не может содержать ссылку, сократите фразу")
    return text


def build_article(docx_path, plan):
    for key in ("slug", "date", "cardTitle", "excerpt", "meta", "cta", "blocks"):
        if key not in plan:
            fail(f"в плане нет поля {key}")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", plan["slug"]):
        fail("slug: только латиница, цифры и дефисы")
    doc = read_docx(docx_path)
    if doc["warnings"] and not plan.get("ignore_warnings"):
        fail("docx требует внимания: " + "; ".join(doc["warnings"]))

    texts = {str(p["n"]): p["text"] for p in doc["paragraphs"]}
    tables = [[[cell for cell in row] for row in table] for table in doc["tables"]]
    removed = []
    for url in plan.get("remove_links", []):
        pattern = re.compile(r"\[([^\]]*)\]\(" + re.escape(url) + r"\)")
        hits = sum(len(pattern.findall(t)) for t in texts.values())
        hits += sum(len(pattern.findall(c)) for table in tables for row in table for c in row)
        if not hits:
            fail(f"ссылка из remove_links не найдена: {url}")
        removed.extend([url] * hits)
        texts = {k: pattern.sub(r"\1", t) for k, t in texts.items()}
        tables = [[[pattern.sub(r"\1", c) for c in row] for row in table] for table in tables]

    fixes = []
    for fix in plan.get("fixes", []):
        if "table" in fix:
            index = fix["table"] - 1
            hits = sum(c.count(fix["from"]) for row in tables[index] for c in row) if 0 <= index < len(tables) else 0
            if hits != 1:
                fail(f"правка в таблице {fix['table']}: «{fix['from']}» должно встречаться ровно один раз")
            tables[index] = [[c.replace(fix["from"], fix["to"]) for c in row] for row in tables[index]]
            fixes.append(f"таблица {fix['table']}: «{fix['from']}» → «{fix['to']}»")
            continue
        key = str(fix["para"])
        if key not in texts or texts[key].count(fix["from"]) != 1:
            fail(f"правка в абзаце {key}: «{fix['from']}» должно встречаться ровно один раз")
        texts[key] = texts[key].replace(fix["from"], fix["to"])
        fixes.append(f"абзац {key}: «{fix['from']}» → «{fix['to']}»")

    for split in plan.get("splits", []):
        key = str(split["para"])
        rest, parts = texts.pop(key, None), []
        if rest is None:
            fail(f"нет абзаца {key} для splits")
        for marker in split["before"]:
            if rest.count(marker) != 1:
                fail(f"абзац {key}: «{marker}» должно встречаться ровно один раз в оставшейся части")
            head, tail = rest.split(marker)
            parts.append(head)
            rest = marker + tail
        parts.append(rest)
        for index, part in enumerate(parts, 1):
            texts[f"{key}.{index}"] = part

    texts = {k: typography(clean_links(t)) for k, t in texts.items()}
    tables = [[["\n".join(typography(clean_links(line)) for line in cell.split("\n")) for cell in row]
               for row in table] for table in tables]

    used = []
    def take(number):
        key = str(number)
        if key not in texts:
            fail(f"абзаца {key} нет в docx (проверьте номер и splits)")
        used.append(key)
        return texts[key]

    title, lead = take(plan.get("title", 1)), take(plan.get("lead", 2))
    blocks, used_tables = [], []
    for block in plan["blocks"]:
        kinds = [key for key in ("p", "h2", "h3", "quote", "ul", "ol", "table") if key in block]
        if len(kinds) != 1:
            fail(f"блок {block}: должен быть ровно один тип")
        kind = kinds[0]
        if kind in ("p", "h2", "h3"):
            blocks.append({"type": kind, "text": decorate(take(block[kind]), block, f"абзац {block[kind]}")})
        elif kind == "quote":
            numbers = block[kind] if isinstance(block[kind], list) else [block[kind]]
            blocks.append({"type": "quote", "paragraphs": [decorate(take(n), block, f"абзац {n}") for n in numbers]})
        elif kind in ("ul", "ol"):
            blocks.append({"type": kind, "items": [decorate(take(n), block, f"абзац {n}") for n in block[kind]]})
        else:
            index = block["table"]
            if not 1 <= index <= len(tables):
                fail(f"таблицы {index} нет в docx")
            used_tables.append(index)
            rows = tables[index - 1]
            item = {"type": "table", "head": rows[0], "rows": rows[1:]}
            for key in ("layout", "caption"):
                if key in block:
                    item[key] = typography(block[key]) if key == "caption" else block[key]
            blocks.append(item)

    skipped = [str(n) for n in plan.get("skip", [])]
    expected = set(texts) - set(skipped)
    missing = sorted(expected - set(used), key=lambda k: [int(x) for x in k.split(".")])
    if missing:
        fail(f"абзацы не вошли в статью: {', '.join(missing)}. Добавьте их в blocks или в skip")
    repeated = sorted({k for k in used if used.count(k) > 1})
    if repeated:
        fail(f"абзацы использованы дважды: {', '.join(repeated)}")
    if sorted(used_tables) != list(range(1, len(tables) + 1)):
        fail(f"таблицы в docx: {len(tables)}, в плане: {used_tables}")

    day = Date.fromisoformat(plan["date"])
    plain = LINK.sub(r"\1", " ".join(texts[k] for k in used))
    minutes = max(1, round(len(re.findall(r"[А-Яа-яЁёA-Za-z0-9]+", plain)) / 180))
    article = {
        "slug": plan["slug"], "title": title, "cardTitle": plan["cardTitle"], "excerpt": plan["excerpt"],
        "lead": lead, "date": plan["date"], "dateLabel": f"{day.day} {MONTHS[day.month - 1]} {day.year}",
        "readingTime": plural_minutes(minutes), "meta": plan["meta"], "cta": plan["cta"], "blocks": blocks,
    }
    if plan.get("cover"):
        article["cover"] = {"src": f"/images/articles/{plan['slug']}.jpg", "alt": plan["cover"]["alt"]}
        if plan["cover"]["image"] not in doc["images"]:
            fail(f"в docx нет картинки {plan['cover']['image']}")

    serialized = json.dumps(article, ensure_ascii=False)
    links = LINK.findall(serialized)
    if len(links) + len(removed) != doc["links"]:
        fail(f"потерялись ссылки: в docx {doc['links']}, в статье {len(links)}, снято {len(removed)}")
    for url in (m[1] for m in links):
        if not url.startswith(("http://", "https://")):
            fail(f"ссылка не на сайт: {url}. Снимите её через remove_links или уточните адрес")
    if re.search(r"[　-鿿]", serialized):
        fail("в тексте иероглифы")

    suspects = []
    for key in used:
        text = LINK.sub(r"\1", texts[key])
        for pattern, name in SUSPECTS:
            for match in re.finditer(pattern, text):
                start = max(0, match.start() - 25)
                suspects.append(f"абзац {key}, {name}: «…{text[start:match.end() + 25]}…»")
    report = {"fixes": fixes, "removed": removed, "skipped": skipped, "links": [m[1] for m in links],
              "suspects": suspects, "minutes": minutes, "blocks": len(blocks), "images": doc["images"]}
    return article, report


def save_cover(data, cover, destination):
    from PIL import Image
    image = Image.open(io.BytesIO(data)).convert("RGB")
    width, height = image.size
    target = round(width * 9 / 16)
    if height > target:
        top = min(round(height * cover.get("crop_top", (height - target) / 2 / height)), height - target)
        image = image.crop((0, top, width, top + target))
    elif height < target:
        new_width = round(height * 16 / 9)
        left = (width - new_width) // 2
        image = image.crop((left, 0, left + new_width, height))
    if image.width > 1280:
        image = image.resize((1280, round(image.height * 1280 / image.width)))
    for quality in (85, 80, 75, 70):
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality, optimize=True)
        if buffer.tell() <= 150_000:
            break
    destination.write_bytes(buffer.getvalue())
    return image.size, buffer.tell()


def write_article(article):
    slug = article["slug"]
    name = re.sub(r"-(.)", lambda m: m.group(1).upper(), slug) + "Article"
    if slug[0].isdigit():
        name = "article" + name[0].upper() + name[1:]
    target = ROOT / "src/lib/articles.ts"
    source = target.read_text()
    marker = "export const articles: Article[] = ["
    if f'"{slug}"' in source or source.count(marker) != 1:
        fail(f"статья {slug} уже есть в articles.ts или не найден список статей")
    body = json.dumps(article, ensure_ascii=False, indent=2)
    source = source.replace(marker, f"export const {name}: Article = {body};\n\n{marker}{name}, ")
    target.write_text(source)
    route = ROOT / "src/app/articles" / slug / "page.tsx"
    route.parent.mkdir(parents=True, exist_ok=True)
    template = (ROOT / "src/app/articles/zarplatnaya-komissiya-2026/page.tsx").read_text()
    route.write_text(template.replace("zarplatnaya-komissiya-2026", slug))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("docx")
    parser.add_argument("plan")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    plan = json.loads(Path(args.plan).read_text())
    article, report = build_article(args.docx, plan)
    print(f"Абзацы и ссылки сошлись. Блоков: {report['blocks']}, ссылок: {len(report['links'])}, чтение: {article['readingTime']}")
    for title, items in (("Правки текста автора", report["fixes"]), ("Снятые ссылки", report["removed"]),
                         ("Пропущенные абзацы", report["skipped"]), ("ПРОВЕРЬТЕ, возможные опечатки", report["suspects"])):
        if items:
            print(f"{title}:")
            for item in items:
                print(f"  - {item}")
    if args.dry_run:
        print("Пробный запуск: проект не изменён.")
        return
    if plan.get("cover"):
        destination = ROOT / "public/images/articles" / f"{plan['slug']}.jpg"
        size, weight = save_cover(report["images"][plan["cover"]["image"]], plan["cover"], destination)
        print(f"Обложка: {destination.relative_to(ROOT)} {size[0]}×{size[1]}, {weight // 1024} КБ")
    write_article(article)
    print(f"Готово: {article['slug']} добавлена первой в список статей.")


if __name__ == "__main__":
    main()

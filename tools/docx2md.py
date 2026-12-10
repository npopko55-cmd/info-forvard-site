#!/usr/bin/env python3
"""Показывает содержимое docx: нумерованные абзацы, таблицы, картинки, предупреждения.

Запуск: python3 tools/docx2md.py статья.docx
Номера абзацев из этого вывода используются в плане импорта (tools/import_article.py).
Текст только читается: скрипт ничего не меняет.
"""
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def runs_text(element, rels):
    out = ""
    for child in element:
        if child.tag == W + "r":
            for node in child:
                if node.tag == W + "t":
                    out += node.text or ""
                elif node.tag == W + "tab":
                    out += "\t"
                elif node.tag == W + "br":
                    out += "\n"
                elif node.tag == W + "noBreakHyphen":
                    out += "-"
        elif child.tag == W + "hyperlink":
            target = rels.get(child.get(R + "id"), "#" + (child.get(W + "anchor") or ""))
            out += f"[{runs_text(child, rels)}]({target})"
        elif child.tag in (W + "ins", W + "smartTag", W + "sdt", W + "sdtContent", W + "fldSimple"):
            out += runs_text(child, rels)
    return out


def merge_split_links(text):
    # Word иногда режет одну ссылку на две соседние с одним адресом
    pattern = re.compile(r"\[([^\]]*)\]\(([^)]+)\)\[([^\]]*)\]\(\2\)")
    while pattern.search(text):
        text = pattern.sub(r"[\1\3](\2)", text)
    return text


def list_formats(archive):
    try:
        root = ET.fromstring(archive.read("word/numbering.xml"))
    except KeyError:
        return {}
    abstract = {
        item.get(W + "abstractNumId"): item.find(W + "lvl").find(W + "numFmt").get(W + "val")
        for item in root.findall(W + "abstractNum")
    }
    return {
        item.get(W + "numId"): abstract.get(item.find(W + "abstractNumId").get(W + "val"), "?")
        for item in root.findall(W + "num")
    }


def read_docx(path):
    with zipfile.ZipFile(path) as archive:
        rels = {}
        if "word/_rels/document.xml.rels" in archive.namelist():
            for item in ET.fromstring(archive.read("word/_rels/document.xml.rels")):
                rels[item.get("Id")] = item.get("Target")
        body = ET.fromstring(archive.read("word/document.xml")).find(W + "body")
        formats = list_formats(archive)
        images = {name: archive.read(name) for name in archive.namelist() if name.startswith("word/media/")}
        has_comments = "word/comments.xml" in archive.namelist()

    def paragraph(node):
        props = node.find(W + "pPr")
        kind = ""
        if props is not None and props.find(W + "numPr") is not None:
            number = props.find(W + "numPr").find(W + "numId")
            kind = formats.get(number.get(W + "val") if number is not None else "", "?")
        runs = [r for r in node.findall(W + "r") if "".join(t.text or "" for t in r.findall(W + "t")).strip()]
        bold = bool(runs) and all(r.find(W + "rPr") is not None and r.find(W + "rPr").find(W + "b") is not None for r in runs)
        return {"list": kind, "bold": bold, "text": merge_split_links(runs_text(node, rels))}

    paragraphs, tables = [], []
    for element in body:
        if element.tag == W + "p":
            item = paragraph(element)
            if item["text"].strip():
                item["n"] = len(paragraphs) + 1
                paragraphs.append(item)
                item["after_table"] = len(tables)
        elif element.tag == W + "tbl":
            tables.append([
                ["\n".join(t for t in (paragraph(p)["text"].strip() for p in cell.findall(W + "p")) if t)
                 for cell in row.findall(W + "tc")]
                for row in element.findall(W + "tr")
            ])

    warnings = []
    if body.findall(".//" + W + "del"):
        warnings.append("есть неподтверждённые удаления (режим правки): попросите автора принять правки")
    if body.findall(".//" + W + "ins"):
        warnings.append("есть неподтверждённые вставки (режим правки): попросите автора принять правки")
    if has_comments:
        warnings.append("в документе есть комментарии: откройте их в Word, они могут менять текст")
    if any("HYPERLINK" in (node.text or "") for node in body.iter(W + "instrText")):
        warnings.append("есть ссылки-поля HYPERLINK: они не извлекаются, адреса будут потеряны")
    links = sum(len(re.findall(r"\]\(", p["text"])) for p in paragraphs)
    links += sum(len(re.findall(r"\]\(", cell)) for table in tables for row in table for cell in row)
    return {"paragraphs": paragraphs, "tables": tables, "images": images, "warnings": warnings, "links": links}


def main():
    doc = read_docx(sys.argv[1])
    table_number = 0
    for item in doc["paragraphs"]:
        while table_number < item["after_table"]:
            table_number += 1
            print_table(table_number, doc["tables"][table_number - 1])
        tags = " ".join(tag for tag in (item["list"], "BOLD" if item["bold"] else "") if tag)
        print(f"{item['n']:03d} [{tags}] {item['text']}")
    while table_number < len(doc["tables"]):
        table_number += 1
        print_table(table_number, doc["tables"][table_number - 1])
    print(f"\nИтого: абзацев {len(doc['paragraphs'])}, таблиц {len(doc['tables'])}, ссылок {doc['links']}")
    for name, data in doc["images"].items():
        print(f"Картинка: {name} ({len(data) // 1024} КБ)")
    for warning in doc["warnings"]:
        print(f"ВНИМАНИЕ: {warning}")


def print_table(number, rows):
    print(f"=== ТАБЛИЦА {number} ===")
    for row in rows:
        print("  | " + " | ".join(cell.replace("\n", " / ") for cell in row))
    print(f"=== КОНЕЦ ТАБЛИЦЫ {number} ===")


if __name__ == "__main__":
    main()

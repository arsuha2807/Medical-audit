"""Official document sections and the limited HTML used by the reader."""

import json
import re
from datetime import UTC, datetime
from html import escape
from html.parser import HTMLParser

from guidelines.catalog import API, VERSION_ID, fetch


class DocumentHTML(HTMLParser):
    tags = frozenset(
        {
            "p",
            "br",
            "b",
            "strong",
            "i",
            "em",
            "u",
            "s",
            "ul",
            "ol",
            "li",
            "table",
            "thead",
            "tbody",
            "tfoot",
            "tr",
            "th",
            "td",
            "caption",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "blockquote",
            "sup",
            "sub",
            "div",
            "span",
        }
    )
    excluded = frozenset({"script", "style", "iframe", "object", "svg", "math", "template"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in self.excluded:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag == "img":
            self.parts.append("<p>[Иллюстрация — см. оригинал PDF]</p>")
        elif tag in self.tags:
            attributes = ""
            if tag in {"td", "th"}:
                for name, value in attrs:
                    if (
                        name in {"colspan", "rowspan"}
                        and value
                        and value.isascii()
                        and value.isdigit()
                        and 1 <= int(value) <= 100
                    ):
                        attributes += f' {name}="{int(value)}"'
            self.parts.append(f"<{tag}{attributes}>")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in self.tags and tag != "br":
            self.parts.append(f"</{tag}>")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag != "br":
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(escape(data))


def document_sections(value, source_id):
    if not VERSION_ID.fullmatch(source_id):
        raise ValueError("Некорректная редакция КР")
    if not isinstance(value, dict) or f"{value.get('code')}_{value.get('version')}" != source_id:
        raise ValueError("Официальный текст относится к другой редакции")
    body = value.get("obj")
    if (
        not isinstance(body, dict)
        or not isinstance(body.get("sections"), list)
        or not 1 <= len(body["sections"]) <= 200
    ):
        raise ValueError("В ответе Минздрава отсутствуют разделы документа")
    sections, year = [], None
    for section in body["sections"]:
        if not isinstance(section, dict) or not isinstance(section.get("id"), str):
            raise TypeError("Некорректный раздел КР")
        if section["id"] == "doc_whole":
            continue
        if section["id"] == "doc_title":
            fields = section.get("data")
            if not isinstance(fields, list):
                raise ValueError("Отсутствуют сведения титульного листа")
            for item in fields:
                if not isinstance(item, dict):
                    raise TypeError("Некорректное поле титульного листа")
                content = item.get("content")
                if item.get("id") == "year" and re.fullmatch(r"20\d{2}", str(content).strip()):
                    year = int(str(content).strip())
            # The editor's title template can contain obsolete IDs; show catalogue metadata above the text.
            continue
        else:
            content = section.get("content")
            if content is not None and not isinstance(content, str):
                raise ValueError("Некорректный текст раздела КР")
            parser = DocumentHTML()
            parser.feed(content or "")
            parser.close()
            html = "".join(parser.parts)
        sections.append(
            {"id": section["id"], "title": str(section.get("title") or section["id"]), "html": html}
        )
    if not sections or not any(section["html"].strip() for section in sections):
        raise ValueError("Получен пустой текст КР")
    return {
        "source_id": source_id,
        "approval_year": year,
        "sections": sections,
        "retrieved_at": datetime.now(UTC).isoformat(),
    }


def fetch_document(source_id):
    if not VERSION_ID.fullmatch(source_id):
        raise ValueError("Некорректная редакция КР")
    raw = fetch(API + "?op=GetClinrec2&id=" + source_id, 20 * 1024 * 1024)
    return document_sections(json.loads(raw), source_id)

"""Paragraphs and aligned table cells from official recommendation HTML."""

import re
import unicodedata
from html.parser import HTMLParser
from typing import NamedTuple

from domain.drugs import SOURCE_DRUGS, class_mentions, drug_mentions, table_medication


class ClinicalBlocks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.parts = [], []
        self.table, self.header = False, ""
        self.cells, self.spans = [], {}
        self.cell = None
        self.row_header = False
        self.rows = 0
        self.previous_first = ""
        self.header_open = True

    def flush(self):
        if self.table:
            return
        text = unicodedata.normalize("NFC", " ".join(" ".join(self.parts).split()))
        self.parts = []
        if text:
            self.blocks.append((text, "", False))

    def finish_row(self):
        if not self.cells:
            return
        values, next_spans, column = [], {}, 0

        def inherited():
            nonlocal column
            while column in self.spans:
                value, remaining = self.spans[column]
                values.append(value)
                if remaining > 1:
                    next_spans[column] = (value, remaining - 1)
                column += 1

        for value, width, height in self.cells:
            inherited()
            for _ in range(width):
                values.append(value)
                if height > 1:
                    next_spans[column] = (value, height - 1)
                column += 1
        inherited()
        self.spans = next_spans
        text = " | ".join(values)
        if not values[0] and (drug_mentions(self.previous_first) or class_mentions(self.previous_first)):
            values[0] = self.previous_first
            text = " | ".join(values)
        self.previous_first = values[0]
        medication_header = (
            self.header_open
            and self.rows > 0
            and (
                sum(bool(drug_mentions(value)) for value in values) >= 2
                or not values[0]
                and any(drug_mentions(value) for value in values)
            )
            and not re.search(r"\d\s*(?:мг|мкг|МЕ|ЕД|мл)\b", text, re.IGNORECASE)
        )
        if (
            self.row_header
            or self.rows == 0
            or medication_header
            or re.match(r"^(?:Вес\s+пациента|Масса\s+тела|Уров\w*\s+гемоглобина)", values[0], re.IGNORECASE)
        ):
            previous = self.header.split(" | ") if self.header else []
            self.header = " | ".join(
                " / ".join(dict.fromkeys(filter(None, [previous[i] if i < len(previous) else "", value])))
                for i, value in enumerate(values)
            )
        elif self.rows > 0:
            self.header_open = False
        self.blocks.append((text, self.header, True))
        self.cells = []
        self.rows += 1

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.flush()
            self.table, self.header, self.rows = True, "", 0
            self.cells, self.spans = [], {}
            self.previous_first = ""
            self.header_open = True
        elif tag == "tr":
            self.finish_row()
            self.row_header = False
        elif tag in {"td", "th"}:
            attrs = dict(attrs)

            def span(name):
                value = attrs.get(name, "1")
                return max(1, min(100, int(value))) if str(value).isdigit() else 1

            self.cell = (span("colspan"), span("rowspan"))
            self.parts = []
            self.row_header |= tag == "th"
        elif tag in {"p", "li", "h1", "h2", "h3", "h4"} and not self.table:
            self.flush()
        elif tag == "sup":
            self.parts.append("^")
        elif tag == "br":
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell:
            self.cells.append(
                (unicodedata.normalize("NFC", " ".join("".join(self.parts).split())), *self.cell)
            )
            self.parts, self.cell = [], None
        elif tag == "tr":
            self.finish_row()
        elif tag == "table":
            self.finish_row()
            self.table = False
        elif tag in {"p", "li", "h1", "h2", "h3", "h4"}:
            if self.table:
                self.parts.append(" ")
            else:
                self.flush()

    def handle_data(self, data):
        # Ignore indentation between cells, but preserve adjacent inline text.
        if not self.table or self.cell:
            self.parts.append(data)


class SourceBlock(NamedTuple):
    section: dict
    text: str
    header: str
    table: bool
    context: list[str]
    medications: list
    classes: list
    inherited: bool


def source_blocks(document):
    parents = {}
    for section in document.get("sections", []):
        title = section["title"]
        numbering = re.match(r"^(\d+(?:\.\d+)*)\b", title)
        if numbering:
            depth = len(numbering[1].split("."))
            parents = {key: value for key, value in parents.items() if key < depth}
            parents[depth] = title
        appendix = section["id"] in {"doc_a3", "doc_b", "doc_g", "doc_criteria"}
        if not re.match(r"^[2-7](?:\.|\s)", title) and not appendix:
            continue
        if appendix:
            parents = {1: title}
        parser = ClinicalBlocks()
        parser.feed(section["html"])
        parser.flush()
        caption, preceding, topic = "", "", ""
        footnotes = {}
        was_table = False
        inner_headings = {}
        for index, (text, header, table) in enumerate(parser.blocks):
            heading = (
                re.match(r"^(\d+\.\d+(?:\.\d+)*)(?:\.|\s)", text) if not table and len(text) < 300 else None
            )
            if heading:
                depth = len(heading[1].split("."))
                inner_headings = {key: value for key, value in inner_headings.items() if key < depth}
                inner_headings[depth] = text
            if not table and re.match(r"^(?:Алгоритм|Схема|Темпы|Порядок)\b", text, re.IGNORECASE):
                topic = text
                caption = text
            if not table and re.match(r"^Таблица\s+(?:[А-ЯA-Z]\d*[. -]?)?\d", text, re.IGNORECASE):
                caption = text
            context = list(parents.values()) + list(inner_headings.values())
            if topic:
                context.append(topic)
            continuation = bool(
                re.match(
                    r"^(?:Комментар|Дозировк|Поддерживающ|Препарат\s|Лечение\s+следует)", text, re.IGNORECASE
                )
            )
            if table:
                if caption:
                    context.append(caption)
                context.append(header)
            elif continuation and preceding:
                context.append(preceding)
            if index + 1 < len(parser.blocks):
                following = parser.blocks[index + 1][0]
                if re.match(r"^[\s(]*(?:УУР|УДД|Уровень\s+убедительности|ЕОК)\b", following, re.IGNORECASE):
                    context.append(following)
            mentions = drug_mentions(text)
            classes = class_mentions(text)
            if table:
                if not mentions and not classes and (entry := table_medication(text, header)):
                    mentions = [entry]
                if not was_table:
                    footnotes = {}
                first_cell = text.split("|")[0]
                cell_names = {name for _, name in drug_mentions(first_cell) + class_mentions(first_cell)}
                for marker in re.findall(r"\^\s*([а-яa-z])\b", text, re.IGNORECASE):
                    footnotes.setdefault(marker, set()).update(cell_names)
            inherited = False
            if not mentions and not classes:
                candidates = [
                    *drug_mentions(header),
                    *class_mentions(header),
                    *drug_mentions(caption if table else ""),
                    *class_mentions(caption if table else ""),
                    *drug_mentions(preceding if not table and continuation else ""),
                    *class_mentions(preceding if not table and continuation else ""),
                    *drug_mentions(topic),
                    *class_mentions(topic),
                ]
                names = {name for _, name in candidates}
                marker = re.match(r"^\^\s*([а-яa-z])\b", text, re.IGNORECASE)
                if marker and footnotes.get(marker[1]):
                    names = footnotes[marker[1]]
                if (
                    len(names) == 1
                    or table
                    and names
                    or topic
                    and names
                    and re.search(r"\+|/|комбинаци\w*|сочетани\w*", topic, re.IGNORECASE)
                ):
                    mentions = [(None, name) for name in sorted(names) if name in SOURCE_DRUGS]
                    classes = [(None, name) for name in sorted(names) if name not in SOURCE_DRUGS]
                    inherited = True
            yield SourceBlock(
                section,
                text,
                header,
                table,
                list(dict.fromkeys(filter(None, context))),
                mentions,
                classes,
                inherited,
            )
            if not table and not re.match(
                r"^[\s(]*(?:УУР|УДД|Уровень\s+убедительности|ЕОК)\b", text, re.IGNORECASE
            ):
                preceding = text
                if not re.match(r"^Таблица\s+(?:[А-ЯA-Z]\d*[. -]?)?\d", text, re.IGNORECASE):
                    caption = ""
            was_table = table

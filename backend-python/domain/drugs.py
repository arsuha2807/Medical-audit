"""Medication names and aliases shared by recommendations and discharge summaries."""

import itertools
import re
from functools import lru_cache

from domain.catalog import DRUG_ALIASES, TERMS, alias_pattern, normalize
from domain.catalog import DRUGS as SOURCE_DRUGS


def word_forms(word):
    if re.fullmatch(r"[а-яё]+-\d+", word):
        stem, suffix = word.rsplit("-", 1)
        return [form + "-" + suffix for form in word_forms(stem)]
    if not re.fullmatch("[а-яё-]+", word) or word in {
        "натрия",
        "калия",
        "кальция",
        "железа",
        "магния",
        "бета",
        "альфа",
        "человека",
        "холина",
        "протамина",
        "пиридостигмина",
        "йохимбина",
    }:
        return [word]
    if word.endswith("ая"):
        return [word, word[:-2] + "ой", word[:-2] + "ую"]
    if word.endswith(("ый", "ой", "ий")):
        return [word, *[word[:-2] + suffix for suffix in ("ого", "ому", "ым", "ом")]]
    if word.endswith("а"):
        return [word, *[word[:-1] + suffix for suffix in ("ы", "и", "е", "у", "ой")]]
    if word.endswith("я"):
        return [word, *[word[:-1] + suffix for suffix in ("и", "е", "ю", "ей")]]
    if word[-1] in "бвгджзклмнпрстфхцчшщ":
        return [word, *[word + suffix for suffix in ("а", "у", "ом", "е")]]
    return [word]


SOURCE_ALIASES = {}
for name, (_, aliases) in SOURCE_DRUGS.items():
    for alias in [name, *aliases]:
        for words in itertools.product(*(word_forms(word) for word in normalize(alias).split())):
            SOURCE_ALIASES[" ".join(words)] = name
SOURCE_ALIASES.update(DRUG_ALIASES)


def terminology_pattern(aliases):
    # Shared prefixes avoid scanning thousands of complete alternatives at every word.
    root = {}
    for alias in aliases:
        node = root
        for letter in alias:
            node = node.setdefault(letter, {})
        node[""] = {}

    def expression(node):
        branches = [
            (r"\s+" if letter == " " else re.escape(letter)) + expression(child)
            for letter, child in node.items()
            if letter
        ]
        body = "|".join(branches)
        if len(branches) > 1:
            body = "(?:" + body + ")"
        return "(?:" + body + ")?" if "" in node and body else body

    return re.compile(r"(?<!\w)" + expression(root) + r"(?!\w)", re.IGNORECASE)


DRUG_PATTERN = terminology_pattern(SOURCE_ALIASES)

DRUG_CLASSES = TERMS["classes"]
CLASS_ALIASES = {normalize(alias): name for name, aliases in DRUG_CLASSES.items() for alias in aliases}
CLASS_PATTERN = alias_pattern(CLASS_ALIASES)


@lru_cache(maxsize=4096)
def source_entities(text):
    drugs = [(match, SOURCE_ALIASES[normalize(match.group())]) for match in DRUG_PATTERN.finditer(text)]
    classes = [(match, CLASS_ALIASES[normalize(match.group())]) for match in CLASS_PATTERN.finditer(text)]
    return (
        [
            item
            for item in drugs
            if not any(m.start() <= item[0].start() and m.end() >= item[0].end() for m, _ in classes)
            and not (re.search(r"антиагрегант\w*\s+кроме\s*$", text[: item[0].start()], re.IGNORECASE))
        ],
        [
            item
            for item in classes
            if not any(m.start() <= item[0].start() and m.end() > item[0].end() for m, _ in drugs)
            and not re.search(r"\([^)]*АТХ[^)]*$", text[: item[0].start()], re.IGNORECASE)
        ],
    )


def drug_mentions(text):
    return source_entities(text)[0]


def table_medication(text, header):
    """Accept an explicit INN cell or a marked drug name, never infer names from running text."""
    column = header.partition("|")[0].strip()
    if not re.fullmatch(
        r"МНН|Международное непатентованное наименование|(?:Название )?препарат[а]?", column, re.IGNORECASE
    ):
        return None
    cell, _, doses = text.partition("|")
    if "препарат" in column.lower() and "**" not in cell:
        return None
    if not re.search(r"\d\s*(?:мкг|мг|мл|г)\b", doses, re.IGNORECASE):
        return None
    name = re.fullmatch(r"([а-яёa-z]{4,50}(?:-[а-яёa-z]{2,30})?)[*^#\s]*", cell, re.IGNORECASE)
    if name:
        return re.match(re.escape(name[1]), text), name[1].capitalize()


def class_mentions(text):
    return source_entities(text)[1]

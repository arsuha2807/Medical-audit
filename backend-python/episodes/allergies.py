"""Extract stated allergens and flag overlap with documented active prescriptions."""

import re

from domain.catalog import DRUGS, TERMS, normalize
from domain.drugs import SOURCE_ALIASES, terminology_pattern

from episodes.sections import HEADINGS

HEADER = re.compile(
    r"\b(?:аллергоанамнез|аллергологический анамнез|аллергии|allergies)"
    r"[ \t]*(?:[:–—-][ \t]*|(?=\r?$))",
    re.IGNORECASE | re.MULTILINE,
)
NEXT_SECTION = re.compile(r"(?i)^\s*[а-яёa-z][а-яёa-z ./-]{1,65}:")
DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:мг|мкг|мл|таб\w*|mg|ml|г)\b", re.IGNORECASE)
NEGATIVE = re.compile(
    r"\b(?:без\s+особенностей|нет\s+аллерги\w*|аллерги\w*\s+нет|не\s+(?:отмеча\w*|указыва\w*|отягощ\w*|"
    r"выявлен\w*|было\s+аллерги\w*|подтвержден\w*)|отрица\w*)\b",
    re.IGNORECASE,
)
UNCERTAIN = re.compile(
    r"\b(?:нет\s+данных|сведени\w*\s+отсутству\w*|подозрени\w*|возможн\w*|неизвест\w*|уточн\w*|сомнительн\w*|под вопросом)\b|\?",
    re.IGNORECASE,
)
OTHER_PERSON = re.compile(r"(?i)\b(?:семейн\w*|у\s+(?:матери|отца|брата|сестры|реб[её]нка))\b")
REACTION = re.compile(
    r"\b(?:аллергическ\w+\s+реакци\w*|аллерги[яю]|непереносимость|"
    r"от[её]к\s+квинке|анафилакс\w*|крапивниц\w*|сыпь|зуд)\s+на\s+",
    re.IGNORECASE,
)
REACTION_ONLY = re.compile(r"(?i)^(?:сыпь|зуд|анафилакс\w*|от[её]к\b|крапивниц\w*|кашель|реакция)\b")
ALLERGENS = dict(SOURCE_ALIASES)
for name, variants in TERMS["allergens"].items():
    for alias in (name, *variants):
        ALLERGENS[normalize(alias)] = name

PATTERN = terminology_pattern(ALLERGENS)
CLASSES = dict(TERMS["allergy_groups"])
CLASSES["статин"] = {name for name, (group, _) in DRUGS.items() if group == "statin"}
BULLET = re.compile(r"^\s*(?:[•*–—-]|\d+[.)])\s+")
ITEM_SPLIT = re.compile(r"\s*(?:,|\bи\b|\bили\b)\s*", re.IGNORECASE)


def new_section(line):
    return (
        HEADER.search(line)
        or HEADINGS.match(line)
        or (NEXT_SECTION.match(line) and normalize(line.split(":", 1)[0]) not in ALLERGENS)
    )


def split_allergies(text, *, with_positions=False):
    sections = []
    remaining = list(text)
    cursor = 0
    for header in HEADER.finditer(text):
        if header.start() < cursor:
            continue
        end = text.find("\n", header.end())
        end = len(text) if end < 0 else end
        body_start = header.end()
        if not text[body_start:end].strip() and end < len(text):
            body_start = end + 1
            candidate_end = text.find("\n", body_start)
            candidate_end = len(text) if candidate_end < 0 else candidate_end
            first = text[body_start:candidate_end]
            if first.strip() and not new_section(first) and not DOSE.search(first):
                end = candidate_end
        while end < len(text):
            next_end = text.find("\n", end + 1)
            next_end = len(text) if next_end < 0 else next_end
            line = text[end + 1 : next_end]
            if (
                new_section(line)
                or DOSE.search(line)
                or not (
                    BULLET.match(line)
                    or REACTION.search(line)
                    or (":" in line and normalize(line.split(":", 1)[0]) in ALLERGENS)
                    or (PATTERN.fullmatch(line.strip(" .\t")) and not NEGATIVE.search(text[body_start:end]))
                )
            ):
                break
            end = next_end
        cursor = end
        raw = text[header.end() : end]
        section = raw.strip()
        start = header.end() + len(raw) - len(raw.lstrip())
        sections.append((start, section) if with_positions else section)
        remaining[header.start() : end] = ["\n" if c == "\n" else " " for c in text[header.start() : end]]
    return "".join(remaining), sections


def allergen_mentions(sections):
    confirmed = {}
    unresolved = False
    for section in sections:
        # An inline header can be followed by unrelated narrative after the first sentence.
        section = re.sub(
            r"\.(?=\s+[^\n])[^\n]*", lambda m: m.group() if REACTION.search(m.group()) else ".", section
        )
        # Keep comma-separated lists together so a negation can govern all their items.
        clauses = re.split(r"[;!\n]|\.(?=\s|$)|\b(?:но|однако)\b", section, flags=re.IGNORECASE)
        for clause in clauses:
            quote = clause.strip()
            clause = BULLET.sub("", clause).strip(" .:-–—")
            if not clause:
                continue
            if (
                clause.casefold() in {"нет", "отсутствует", "отсутствуют"}
                or NEGATIVE.search(clause)
                or OTHER_PERSON.search(clause)
            ):
                continue
            if UNCERTAIN.search(clause):
                unresolved = True
                continue
            reaction = REACTION.search(clause)
            if reaction:
                clause = clause[reaction.end() :]
            clause = re.sub(r"(?i)^(?:на|со слов пациента[: ,]+)\s+", "", clause)
            clause = re.split(r"\s+[–—-]\s+|\(|:", clause, maxsplit=1)[0].strip()
            for item in ITEM_SPLIT.split(clause):
                item = item.strip()
                if not item:
                    continue
                hits = [ALLERGENS[normalize(m.group())] for m in PATTERN.finditer(normalize(item))]
                if hits:
                    for name in hits:
                        confirmed[normalize(name)] = (name, quote)
                    continue
                # Preserve a short explicit but uncatalogued target for review.
                if (
                    not REACTION_ONLY.match(item)
                    and not DOSE.search(item)
                    and not re.search(
                        r"(?i)\b(?:сведени\w*|реакци\w*|аллерги\w*|анамнез|иные|непереносимость|данн\w*)\b",
                        item,
                    )
                    and re.fullmatch(r"[а-яёa-z][а-яёa-z -]{1,65}", item, re.IGNORECASE)
                    and (reaction or len(item.split()) <= 3)
                ):
                    confirmed[normalize(item)] = (item, quote)
                else:
                    unresolved = True
    return confirmed, unresolved


def allergy_review(sections, facts, *, conflict_messages=True):
    if not any(section for _, section in sections):
        return ["Аллергоанамнез: сведения отсутствуют или не распознаны; требуется экспертная оценка."], []
    allergens = {}
    unresolved = False
    for offset, section in sections:
        mentions, ambiguous = allergen_mentions([section])
        unresolved |= ambiguous
        for key, (name, quote) in mentions.items():
            relative = section.find(quote)
            allergens.setdefault(key, (name, quote, offset + relative if relative >= 0 else None))

    medications = []
    for fact in facts:
        if fact["fact_type"] != "drug" or fact.get("assertion") not in {"present", "uncertain", "planned"}:
            continue
        name = fact["fact_name"]
        key = normalize(ALLERGENS.get(normalize(name), name))
        medications.append((fact, {key, *key.split(" + ")}))

    warnings = []
    conflicts = {}
    if unresolved:
        warnings.append("Аллергоанамнез: аллерген не определён однозначно; требуется экспертная оценка.")
    for key, (allergen, quote, start) in sorted(allergens.items()):
        group = {normalize(name) for name in CLASSES.get(key, ())}
        matched = False
        for fact, components in medications:
            if key in components:
                kind = "confirmed_match" if fact["assertion"] == "present" else "possible_match"
                message = (
                    "совпадение упомянутого аллергена и препарата"
                    if kind == "confirmed_match"
                    else "аллерген совпадает с возможным назначением"
                )
            elif components & group:
                kind = "drug_class"
                message = f"препарат из указанной группы «{allergen}»"
            else:
                continue
            matched = True
            if conflict_messages:
                warnings.append(
                    f"Аллергоанамнез: {message} ({fact['fact_name']}); требуется проверка врачом."
                )
            scope = fact.get("scope")
            conflict = conflicts.setdefault(
                (key, normalize(fact["fact_name"]), scope, kind),
                {
                    "allergen": allergen,
                    "allergy_text": quote,
                    "start": start,
                    "medication": fact["fact_name"],
                    "scope": scope,
                    "kind": kind,
                    "medication_pages": [],
                },
            )
            conflict["medication_pages"] = sorted(
                set(conflict["medication_pages"]) | {box["page"] for box in fact.get("boxes", [])}
            )
        if not matched:
            warnings.append(f"Аллергоанамнез: упоминание аллергена ({allergen}); требуется проверка врачом.")
    return list(dict.fromkeys(warnings)), list(conflicts.values())

"""Compile locally supported criteria from the official document, retaining evidence."""

import hashlib
import re

import pymupdf
from domain.catalog import PROCEDURE_ALIASES, alias_pattern, normalize
from domain.drugs import SOURCE_DRUGS
from domain.schemas import Rule
from rules.doses import DOSE, VERIFIED_DOSE, administration_route

from guidelines.attributes import extract_attributes
from guidelines.blocks import SourceBlock, source_blocks
from guidelines.grammar import GRAMMAR_VERSION
from guidelines.unresolved import classify_unassigned

COMPILER_VERSION = "10-" + GRAMMAR_VERSION
PROCEDURE_PATTERN = alias_pattern(PROCEDURE_ALIASES)
RECOMMENDATION = re.compile(r"рекоменд\w*|следует|необходимо|показан\w*|назнач\w*", re.IGNORECASE)
LIMITATION = re.compile(
    r"\b(?:если|при|после|перед|кроме|исключ\w*|противопоказ\w*|непереносим\w*|"
    r"альтернатив\w*|вместо|или|либо|нагрузоч\w*|начальн\w*|стартов\w*|целев\w*|"
    r"титр\w*|максимальн\w*|минимальн\w*|дет\w*|беремен\w*|дней|недел\w*|месяц\w*|внутривен\w*|"
    r"сублингвальн\w*|в/в|СКФ|ЧКВ|ХБП|ФВ|клиренс|риск\w*|масс\w*|возраст\w*|"
    r"однократно|двукратно|дважды|трижды|утром|вечером|ежедневно|каждые|через|повторн\w*)\b",
    re.IGNORECASE,
)
PATIENT_SUBGROUP = re.compile(r"(?:пациент\w*|больн\w*)\s+(?:с|без|у|старше|младше)\b", re.IGNORECASE)
TREATMENT_PHASE = re.compile(
    r"(?P<discharge>\b(?:при|после)\s+выписк[еи]\b)|"
    r"(?P<inpatient_treatment>\b(?:в\s+стационаре|стационарное\s+лечение|на\s+стационарном\s+этапе)\b)",
    re.IGNORECASE,
)
EF_CONDITION = re.compile(
    r"при\s+ФВ\s+ЛЖ\s*(менее|ниже|более|выше|не\s+более|не\s+менее|<=|>=|≤|≥|<|>)\s*(\d+(?:[.,]\d+)?)\s*%",
    re.IGNORECASE,
)


def compact(value):
    return re.sub(r"[\s\u00ad\u0002]+", "", value).casefold().replace("ё", "е")


def unique_page(pages, anchors):
    hits = {i for i, page in enumerate(pages, 1) if any(anchor and anchor in page for anchor in anchors)}
    return next(iter(hits)) if len(hits) == 1 else None


def explicit_dose(block, names):
    if len(names) != 1:
        return ""
    doses = list(VERIFIED_DOSE.finditer(block.text))
    if len(doses) != 1 or len(list(DOSE.finditer(block.text))) != 1:
        return ""
    dose = doses[0]
    for mention, _ in block.medications:
        if mention is None or mention.end() > dose.start():
            continue
        if re.fullmatch(
            r"[\s*#®):–—-]*(?:(?:в\s+(?:суточной\s+)?доз(?:е|ировке)|по)\s*)?",
            block.text[mention.end() : dose.start()],
            re.IGNORECASE,
        ):
            return dose.group().strip()
    return ""


def review_reason(page, scope, table):
    if page is None:
        return "Точная страница положения в оригинале КР не установлена."
    if scope is None:
        return "Этап лечения в КР не установлен однозначно."
    if table:
        return "Таблица содержит несколько этапов или условий дозирования."
    return "Условия применения или схема дозирования требуют дополнительных данных."


def medication_fields(block, name, pages, page, dose, scope, recommendation, predicate, condition_text):
    is_drug = any(drug == name for _, drug in block.medications)
    category = "source_medication" if is_drug else "medication_class"
    if name in SOURCE_DRUGS:
        category = SOURCE_DRUGS[name][0]
    attributes = extract_attributes(
        block.text,
        name,
        category,
        header=block.header,
        table=block.table,
        context=block.context,
        entity_type="drug" if is_drug else "drug_class",
    )
    executable = bool(
        dose
        and page
        and scope
        and recommendation
        and not block.inherited
        and name in SOURCE_DRUGS
        and re.match(r"^[235](?:\.|\s)", block.section["title"])
        and not any(
            attributes[key] for key in ("issues", "unassigned_dosage", "contraindication", "alternatives")
        )
        and len(attributes["dosage"]) == 1
        and attributes["dosage"][0]["link_confirmed"]
    )
    fields = {
        "category": category,
        "dosage": dose,
        "dose_candidates": list(dict.fromkeys(d["text"] for d in attributes["dosage"])),
        "route": administration_route(block.text),
        "scope": scope,
        "source_attributes": attributes,
        "recommendation_class": attributes["recommendation_class"] or "",
        "contraindication": "; ".join(attributes["contraindication"]),
        "preparation_note": "" if executable else review_reason(page, scope, block.table),
    }
    if executable and predicate:
        fields.update(condition=condition_text, applies_when=predicate)
    if not page and not attributes["dosage"]:
        # A name near a page boundary can anchor a citation, never a dose.
        anchors = [
            compact(block.text[max(0, m.start() - 30) : m.end() + 30])
            for m, drug in block.medications
            if m is not None and drug == name
        ]
        anchor_page = unique_page(pages, anchors)
        if anchor_page:
            fields["source_locator"] = f"PDF page {anchor_page}"
    return executable, fields


def block_rules(block: SourceBlock, pages, source_id, digest, seen):
    text = block.text
    title = block.section["title"]
    recommendation = bool(RECOMMENDATION.search(text))
    names = {name for _, name in block.medications + block.classes}
    procedures = []
    if title.startswith("2") and recommendation:
        procedures = [PROCEDURE_ALIASES[normalize(m.group())] for m in PROCEDURE_PATTERN.finditer(text)]
    if not names and not procedures:
        return

    needle = compact(text).replace("|", "")
    page = unique_page(pages, [needle.replace("^**", "**") if block.table else needle])
    locator = f"PDF page {page}" if page else f"Section {block.section['id']}"
    context = " ".join(dict.fromkeys([*block.context, block.header, text]))
    scope, predicate, condition, limited = applicability(text, context, block.context)
    dose = explicit_dose(block, names)
    for name in [*sorted(names), *procedures]:
        key = (block.section["id"], text, name, block.header, tuple(block.context))
        if key in seen:
            continue
        seen.add(key)
        if name in names:
            executable, fields = medication_fields(
                block, name, pages, page, dose, scope, recommendation and not limited, predicate, condition
            )
        else:
            executable = bool(page and not limited and not block.table)
            fields = {
                "category": "procedure",
                "dosage": "",
                "source_attributes": extract_attributes(
                    text, name, "procedure", header=block.header, table=block.table, context=block.context
                ),
                "preparation_note": ""
                if executable
                else "Необходимо подтвердить сроки и показания к обследованию.",
            }
        identifier = hashlib.sha256(repr(key).encode()).hexdigest()[:16]
        fields.setdefault("source_locator", locator)
        fields.setdefault("condition", "" if executable else context)
        yield Rule(
            rule_id=f"{source_id}-auto-{identifier}",
            drug=name,
            required=executable and bool(re.search(r"всем\s+(?:пациентам|больным)", text, re.IGNORECASE)),
            review_applicability=not executable,
            source_text=text,
            source_id=source_id,
            guideline_version=source_id,
            source_sha256=digest,
            origin="automatic",
            compiler_version=COMPILER_VERSION,
            source_section=title,
            source_section_id=block.section["id"],
            **fields,
        ).model_dump()


def compile_document(document, pdf_data, source_id, digest):
    """Parse HTML once, retaining unmatched quantities alongside compiled rules."""
    with pymupdf.open(stream=pdf_data, filetype="pdf") as pdf:
        pages = [compact(page.get_text()) for page in pdf]
    rules, seen = [], set()
    audit = {"unresolved_fragments": [], "classified_fragments": []}
    for block in source_blocks(document):
        record = classify_unassigned(block)
        if record:
            key = "unresolved_fragments" if record["disposition"] == "unresolved" else "classified_fragments"
            audit[key].append(record)
        rules.extend(block_rules(block, pages, source_id, digest, seen))
    return rules, audit


def applicability(text, context, attribute_context):
    phases = {item.lastgroup for item in TREATMENT_PHASE.finditer(context)}
    scope = next(iter(phases)) if len(phases) == 1 else None
    qualifiers = TREATMENT_PHASE.sub("", context) if scope else context
    conditions = list(EF_CONDITION.finditer(text))
    predicate = None
    if len(conditions) == 1:
        match = conditions[0]
        predicate = {
            "fact_name": "ФВ ЛЖ",
            "operator": {
                "менее": "lt",
                "ниже": "lt",
                "<": "lt",
                "более": "gt",
                "выше": "gt",
                ">": "gt",
                "не более": "le",
                "<=": "le",
                "≤": "le",
                "не менее": "ge",
                ">=": "ge",
                "≥": "ge",
            }[normalize(match[1])],
            "value": float(match[2].replace(",", ".")),
            "unit": "%",
        }
        qualifiers = EF_CONDITION.sub("", qualifiers)
    limited = bool(
        LIMITATION.search(qualifiers)
        or PATIENT_SUBGROUP.search(qualifiers)
        or re.search(r"\bне\b|нельзя|запрещ\w*|\d+\s*[-–—]\s*\d+\s*раз", qualifiers, re.IGNORECASE)
        or re.search(
            r"противопоказ\w*|за исключением|при условии", " ".join(attribute_context), re.IGNORECASE
        )
    )

    return scope, predicate, match.group() if predicate else "", limited

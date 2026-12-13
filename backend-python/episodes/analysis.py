import hashlib
import os
import re
from uuid import uuid4

from models import clinical_ner
from rules.checks import clinical_checks
from rules.evaluation import (
    automatic_rules_for_diagnosis,
    evaluate_quality,
    get_rules_for_diagnosis,
)

from episodes.allergies import allergy_review, split_allergies
from episodes.facts import confirm_explicit_prescription, extract_facts_from_text
from episodes.pdf import extract_document, locate_span
from episodes.sections import (
    main_diagnosis,
    secondary_codes,
    treatment_sections,
)


def analyze_document(
    data, diagnosis_override, all_rules, rules_version, max_pages, max_chars, strict_codes=False
):
    text, layout = extract_document(data, max_pages, max_chars)
    recognize_name = clinical_ner.diagnosis_name if clinical_ner.enabled() else None
    pdf_diagnosis, diagnosis_name = main_diagnosis(text, recognize_name)
    use_override = bool(diagnosis_override and (not strict_codes or pdf_diagnosis is None))
    diagnosis = diagnosis_override if use_override else pdf_diagnosis
    if not diagnosis and not strict_codes:
        raise ValueError("Основной диагноз не определён однозначно. Укажите код МКБ-10.")
    rules = (
        automatic_rules_for_diagnosis(all_rules, diagnosis)
        if strict_codes
        else get_rules_for_diagnosis(all_rules, diagnosis)
    )
    if not rules and not strict_codes:
        raise ValueError(f"Нет правил для диагноза {diagnosis}. Резервные назначения не подставляются.")
    clinical_text, allergies = split_allergies(text, with_positions=True)
    if strict_codes:
        sections = list(treatment_sections(clinical_text))
        secondary = secondary_rules(text, diagnosis, sections, all_rules)
        source_names = {
            r["drug"]
            for group in (rules, *secondary.values())
            for r in group
            if r.get("origin") == "automatic" and r["category"] == "source_medication"
        }
        facts = treatment_facts(clinical_text, sections, source_names)
    else:
        sections = None
        facts = extract_facts_from_text(clinical_text)
    for fact in facts:
        for span in fact["spans"]:
            span["text"] = text[span["start"] : span["end"]]
        fact["boxes"] = [
            box for span in fact["spans"] for box in locate_span(layout, span["start"], span["end"])
        ]
    warnings_geometry = any(not f["boxes"] for f in facts)
    scopes = {scope for scope, _, _ in sections} if sections is not None else None
    allergy_messages, allergy_conflicts = allergy_review(allergies, facts, conflict_messages=not strict_codes)
    if strict_codes:
        treatment_rules = [
            dict(rule, scope="inpatient_treatment")
            if rule.get("origin", "manual") == "manual" and not rule.get("scope")
            else rule
            for rule in rules
            if rule["category"] != "procedure" and rule.get("scope") != "discharge"
        ]
        results = (
            clinical_checks(treatment_rules, facts, scopes, allergy_conflicts, secondary) if sections else []
        )
        score = None
    else:
        results, score = evaluate_quality(rules, facts)
    warnings = []
    if not diagnosis:
        warnings.append(
            "Основной диагноз не определён однозначно. Укажите код МКБ-10 для клинической оценки."
        )
    elif not rules:
        warnings.append(
            f"Для {diagnosis} нет подготовленных критериев из действующих КР. Доступны извлечённые данные эпикриза."
        )
    if strict_codes and "inpatient_treatment" not in scopes:
        warnings.append("Блок проведённого лечения не найден. Назначения для сверки не извлечены.")
    if diagnosis_override and pdf_diagnosis and diagnosis_override != pdf_diagnosis:
        selected = "указанный врачом код" if use_override else "основной диагноз из эпикриза"
        warnings.append(
            f"Врач указал {diagnosis_override}. В PDF найден {pdf_diagnosis}. Использован {selected}."
        )
    if os.getenv("ENABLE_GLINER", "false").lower() != "true":
        warnings.append("GLiNER отключён. Выполнен словарно-символьный анализ.")
    for conflict in allergy_conflicts:
        start = conflict.pop("start")
        quote = conflict["allergy_text"]
        conflict["allergy_pages"] = (
            sorted({box["page"] for box in locate_span(layout, start, start + len(quote))})
            if start is not None
            else []
        )
    warnings.extend(allergy_messages)
    needs_review = (
        not rules
        or not strict_codes
        or bool(allergy_messages or allergy_conflicts)
        or warnings_geometry
        or any(r["status"] == "REVIEW_REQUIRED" for r in results)
        or any(f["assertion"] == "uncertain" for f in facts)
    )
    if warnings_geometry:
        warnings.append("Для части фактов координаты PDF не подтверждены. Подсветка отсутствует.")
    if not strict_codes:
        warnings.insert(0, "Набор правил является демонстрационным и требует клинической валидации.")
    return {
        "analysis_id": str(uuid4()),
        "diagnosis": diagnosis,
        "quality_score": score,
        "diagnosis_name": diagnosis_name if diagnosis == pdf_diagnosis else None,
        "results": results,
        "extracted_facts": facts,
        "warnings": warnings,
        "allergy_conflicts": allergy_conflicts,
        "rules_version": rules_version,
        "requires_review": needs_review,
        "document_sha256": hashlib.sha256(data).hexdigest(),
        "diagnosis_source": "user" if use_override else ("pdf" if pdf_diagnosis else None),
        "page_count": max((p[0] for p in layout), default=0),
        "extraction_mode": "rubert_gliner"
        if clinical_ner.enabled()
        else "hybrid"
        if os.getenv("ENABLE_GLINER", "false").lower() == "true"
        else "dictionary",
    }


def secondary_rules(text, diagnosis, sections, all_rules):
    secondary = {}
    if diagnosis and sections:
        for code in dict.fromkeys(secondary_codes(text)):
            if code != diagnosis:
                secondary[code] = [
                    r
                    for r in automatic_rules_for_diagnosis(all_rules, code)
                    if r.get("origin") == "automatic"
                    and r["category"] != "procedure"
                    and r.get("scope") != "discharge"
                ]

    return secondary


def treatment_facts(clinical_text, sections, source_names):
    facts = []
    for scope, start, end in sections:
        section = clinical_text[start:end].replace("\n", " ").replace("\r", " ")
        line_start = clinical_text.rfind("\n", 0, start) + 1
        dates = re.compile(r"^[ \t]*(\d{2}\.\d{2}\.\d{4})\b", re.MULTILINE).finditer(
            clinical_text, line_start, end
        )
        next_date = next(dates, None)
        date = None
        extracted = (
            extract_facts_from_text(section, source_names)
            if source_names
            else extract_facts_from_text(section)
        )
        for fact in extracted:
            if fact["fact_type"] != "drug":
                continue
            confirm_explicit_prescription(fact, section)
            while next_date and next_date.start() <= start + fact["spans"][0]["start"]:
                date = next_date[1]
                next_date = next(dates, None)
            if date:
                fact["treatment_date"] = date
            fact["scope"] = scope
            fact["fact_id"] = f"f{len(facts) + 1}"
            for span in fact["spans"]:
                span["start"] += start
                span["end"] += start
            facts.append(fact)

    return facts

import re

from domain.catalog import canonical_name, normalize
from domain.drugs import drug_mentions

from rules.courses import prescription_course, prescription_value
from rules.doses import DAILY, compare_prescription_doses, dose_signature
from rules.evaluation import _predicate, evaluate_quality
from rules.evidence import (
    procedure_variant,
    recommends_examination,
    recommends_medication,
    table_reference,
)


def clinical_checks(rules, facts, scopes, allergy_conflicts, secondary=None):
    """Report each medication once per treatment phase, retaining its evidence."""
    groups, context = {}, []
    for fact in facts:
        if fact["fact_type"] != "drug":
            context.append(fact)
        elif fact.get("cancelled") or fact["assertion"] in {"present", "uncertain", "planned"}:
            key = canonical_name(fact["fact_name"]), fact["scope"]
            groups.setdefault(key, []).append(fact)

    by_name = {}
    for rule in rules:
        if rule["category"] != "procedure":
            for name in {canonical_name(n) for n in [rule["drug"], *rule.get("alternatives", [])]}:
                by_name.setdefault(name, []).append(rule)

    results = examinations_and_missing(rules, facts, scopes, context)
    extra = {}
    for code, items in (secondary or {}).items():
        for r in items:
            if r.get("source_id"):
                extra.setdefault(canonical_name(r["drug"]), {}).setdefault(r["rule_id"], (code, r))
    official = bool(extra) or any(r.get("origin") == "automatic" and r.get("source_id") for r in rules)
    for (name, scope), events in groups.items():
        mentions, history, state = prescription_course(events)
        if not mentions:
            continue
        candidates = [
            r
            for r in by_name.get(name, [])
            if r.get("scope") in {None, scope}
            and (r.get("origin") == "automatic" or (r.get("scope") or "discharge") == scope)
            and _predicate(r.get("applies_when"), context) is not False
        ]
        primary_ids = {r.get("rule_id") for r in candidates}
        supplemental = {
            i: (code, r)
            for i, (code, r) in extra.get(name, {}).items()
            if i not in primary_ids
            and r.get("scope") in {None, scope}
            and _predicate(r.get("applies_when"), context) is not False
        }
        if not any(r.get("dosage") or r.get("dose_candidates") for r in candidates):
            candidates.extend(r for _, r in supplemental.values())
        conflict = next(
            (
                c
                for c in allergy_conflicts
                if c["kind"] == "confirmed_match"
                and canonical_name(c["medication"]) == name
                and c["scope"] == scope
            ),
            None,
        )
        if not candidates and not conflict and not official:
            continue
        checked, _ = evaluate_quality(candidates, mentions + context, legacy_checks=False, scopes=scopes)
        result, dose_comparison = choose_evidence(checked, candidates, name, mentions, context, official)
        result = explain_missing_dose(
            result, candidates, rules, secondary, name, mentions, checked, official, dose_comparison
        )
        if result.get("rule_id") in supplemental:
            result["reference_code"] = supplemental[result["rule_id"]][0]
        result.update(treatment_history=history, treatment_state=state)
        if conflict:
            result.update(
                status="NON_COMPLIANT",
                explanation=f"Назначен препарат, указанный в аллергоанамнезе ({conflict['allergen']}).",
                allergy_conflict=True,
            )
        targets = [f["fact_id"] for f in mentions if f.get("fact_id")]
        ids = [f["fact_id"] for f in events if f.get("fact_id")]
        values = {}
        for fact in mentions:
            key = dose_signature(fact), fact["assertion"]
            values.setdefault(key, prescription_value(fact))
        result.update(
            drug=name,
            scope=scope,
            target_fact_ids=targets,
            actual_values=list(values.values()),
            matched_fact_ids=list(dict.fromkeys([*ids, *result.get("matched_fact_ids", [])])),
            episode_pages=sorted({b["page"] for f in events for b in f.get("boxes", [])}),
        )
        results.append(result)
    return results


def examinations_and_missing(rules, facts, scopes, context):
    # Keep examinations and missing required criteria even without a matching medication.
    other, _ = evaluate_quality(
        [r for r in rules if r["category"] == "procedure" or r["required"]],
        facts,
        legacy_checks=False,
        scopes=scopes,
    )
    results = []
    exam_references = {}
    fact_by_id = {f.get("fact_id"): f for f in context}
    holter_pages = {
        box["page"]
        for fact in context
        if fact["fact_name"] == "Холтер" and fact["assertion"] == "present"
        for box in fact.get("boxes", [])
    }
    for row in other:
        if row["scope"] == "inpatient_exam" and row["target_fact_ids"]:
            key = canonical_name(row["drug"]), tuple(row["target_fact_ids"])
            text = row["source_text"]
            recommended = recommends_examination(key[0], text)
            rank = (
                row["status"] in {"COMPLIANT", "NON_COMPLIANT"},
                recommended,
                (row["source_locator"] or "").startswith("PDF page "),
            )
            previous = exam_references.get(key)
            if previous is None or rank > previous[0]:
                states = {fact_by_id[i]["assertion"] for i in row["target_fact_ids"]}
                observation = (
                    "Выполнено"
                    if "present" in states
                    else "Не выполнено"
                    if states == {"negated"}
                    else "Выполнение не подтверждено"
                )
                variant = procedure_variant(row["drug"], text)
                if (
                    variant == "monitoring"
                    and "present" not in states
                    and holter_pages.intersection(row["episode_pages"])
                ):
                    continue
                if variant == "stress":
                    row["drug"] += " с нагрузкой"
                elif variant == "monitoring":
                    row["drug"] = "Мониторирование ЭКГ"
                row.update(
                    actual_values=[observation],
                    guideline_match="RECOMMENDED" if recommended else "MENTIONED",
                    explanation="" if row["status"] == "REVIEW_REQUIRED" else row["explanation"],
                )
                exam_references[key] = (rank, row)
        elif row["scope"] == "inpatient_exam" or (
            row["status"] in {"CATEGORY_MISSING_REQUIRED", "REVIEW_REQUIRED"} and not row["target_fact_ids"]
        ):
            results.append(row)
    results.extend(row for _, row in exam_references.values())

    return results


def choose_evidence(checked, candidates, name, mentions, context, official):
    assessed = [r for r in checked if r["status"] in {"COMPLIANT", "NON_COMPLIANT"}]
    exact = [r for r in checked if re.fullmatch(r"PDF page [1-9]\d*", r["source_locator"] or "")]
    recommendation_ids = {r.get("rule_id") for r in candidates if recommends_medication(r, name)}
    mention_ids = {
        r.get("rule_id")
        for r in candidates
        if r.get("source_id") and any(drug == name for _, drug in drug_mentions(r.get("source_text", "")))
    }
    recommendations = [r for r in checked if r["rule_id"] in recommendation_ids]
    named_sources = [r for r in exact + checked if r["rule_id"] in mention_ids]
    dose_rules = [
        r
        for r in candidates
        if r.get("rule_id") in recommendation_ids
        and _predicate(r.get("applies_when"), context) is True
        and not any(r.get("route") and f.get("route") and r["route"] != f["route"] for f in mentions)
    ]
    dose_comparison = compare_prescription_doses(dose_rules, mentions)
    reference = [
        r
        for r in exact
        if r["dosage"]
        and "dose_status" in r
        and r["rule_id"] in recommendation_ids
        and "|" not in r["source_text"]
    ]
    explicit_ids = {r.get("rule_id") for r in candidates if r["dosage"]}
    # A drug-specific schedule in one recommendation takes precedence over doses
    # extracted from comparisons, combinations or other contextual references.
    reference = [r for r in reference if r["rule_id"] in explicit_ids] or reference
    conflicting_references = (
        len({DAILY.sub(" в сутки", re.sub(r"\s*[-–—]\s*", "-", normalize(r["dosage"]))) for r in reference})
        > 1
    )
    if conflicting_references:
        reference = []
    statuses = {r["status"] for r in assessed}
    exact_recommendations = [r for r in exact if r["rule_id"] in recommendation_ids]
    chosen = next(
        iter(assessed or reference or exact_recommendations or recommendations or named_sources), None
    )
    result = dict(
        chosen
        or {
            "dosage": "",
            "condition": "",
            "status": "REVIEW_REQUIRED",
            "explanation": "В сохранённых КР не найдена однозначная схема для этого назначения.",
        }
    )
    if len(statuses) > 1 or (not assessed and not reference):
        if len(statuses) > 1 or conflicting_references:
            reason = "В КР найдены разные схемы для этого назначения."
        elif recommendations or named_sources:
            confirmed = [f for f in mentions if f["assertion"] == "present"]
            if not confirmed:
                reason = "В эпикризе назначение не подтверждено."
            elif len({dose_signature(f) for f in confirmed}) > 1:
                reason = "В этом разделе эпикриза записаны разные схемы приёма."
            else:
                reason = "В найденном положении КР нет сопоставимой схемы дозирования."
        else:
            reason = ""
        result.update(status="REVIEW_REQUIRED", dosage="", condition="", explanation=reason)
        result.pop("dose_status", None)
        result.pop("dose_reference", None)
        result.pop("dose_note", None)
    elif result.get("dose_reference"):
        result["explanation"] = ""
    if dose_comparison is not None:
        selected = next(row for row in checked if row["rule_id"] == dose_comparison["rule_id"])
        result = dict(
            selected,
            **dose_comparison,
            status=dose_comparison["dose_status"],
            explanation="",
            dose_reference=False,
        )
        if result["status"] == "COMPLIANT":
            result["explanation"] = "Дозировка в эпикризе соответствует указанной схеме действующей КР."
        elif result["status"] == "NON_COMPLIANT":
            result["explanation"] = "Дозировка в эпикризе выходит за пределы указанной схемы действующей КР."
        else:
            result["explanation"] = ""
    if recommendations:
        result["guideline_match"] = "RECOMMENDED"
    elif named_sources:
        result["guideline_match"] = "MENTIONED"
    elif official and not assessed:
        result["guideline_match"] = "NOT_FOUND"

    return result, dose_comparison


def explain_missing_dose(
    result, candidates, rules, secondary, name, mentions, checked, official, dose_comparison
):
    if dose_comparison is None and not result.get("dose_status") and official:
        sources = candidates or [*rules, *(r for items in (secondary or {}).values() for r in items)]
        source_ids = sorted({r["source_id"] for r in sources if r.get("source_id")})
        source_label = ", ".join(source_ids)
        if not candidates:
            result.update(
                comparison_issue="DRUG_NOT_FOUND",
                explanation=f"В выбранных положениях КР {source_label} препарат «{name}» не указан по наименованию. Числовой схемы для сверки нет.",
            )
            if len(source_ids) == 1:
                source = next(r for r in sources if r.get("source_id") == source_ids[0])
                for field in ("source_id", "source_sha256", "guideline_version"):
                    result[field] = source.get(field)
        elif not any(r.get("dosage") or (r.get("source_attributes") or {}).get("dosage") for r in candidates):
            result.update(
                comparison_issue="SOURCE_DOSE_MISSING",
                explanation=f"В положениях КР {source_label}, где указан препарат «{name}», числовая дозировка отсутствует. Доза из эпикриза распознана.",
            )
        else:
            result.update(
                comparison_issue="SOURCE_DOSE_UNRESOLVED",
                explanation=f"В КР {source_label} найдены дозовые указания для препарата «{name}», но единственная сопоставимая схема не определена. Откройте текст и условия КР.",
            )
    if result.get("comparison_issue") == "SOURCE_DOSE_UNRESOLVED":
        tables = [
            (r, ref)
            for r in candidates
            if canonical_name(r["drug"]) == name and (ref := table_reference(r, mentions))
        ]
        if len(tables) == 1:
            rule, ref = tables[0]
            result = dict(
                next(row for row in checked if row["rule_id"] == rule["rule_id"]),
                **ref,
                status="REVIEW_REQUIRED",
                dosage="",
                guideline_match="MENTIONED",
                explanation="Этап лечения и условия применения таблицы по одному коду МКБ не подтверждены.",
            )
            for field in ("dose_status", "dose_reference", "dose_note"):
                result.pop(field, None)

    return result

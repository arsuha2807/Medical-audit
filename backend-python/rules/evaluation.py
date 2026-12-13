import operator
import re

from domain.catalog import canonical_name
from domain.schemas import Rule

from rules.doses import (
    UNIT_SCALE,
    _dose_status,
    _number,
    compare_dose_for_review,
    dose_signature,
)
from rules.evidence import procedure_variant


def get_rules_for_diagnosis(all_rules_data: dict, diagnosis_code: str) -> list[dict]:
    code = diagnosis_code.upper()
    return all_rules_data.get(code, all_rules_data.get(code.split(".")[0], []))


def automatic_rules_for_diagnosis(catalogue, code):
    if not code:
        return []
    selected = list(catalogue.get(code, []))
    parent = code.split(".")[0]
    if parent != code:
        known = {rule.get("rule_id") for rule in selected}
        selected.extend(
            rule
            for rule in catalogue.get(parent, [])
            if rule.get("origin") == "automatic" and rule.get("rule_id") not in known
        )
    return selected


def _predicate(predicate: dict | None, facts: list[dict]) -> bool | None:
    if not predicate:
        return True
    values = [
        f
        for f in facts
        if canonical_name(f["fact_name"]) == canonical_name(predicate["fact_name"])
        and f.get("assertion", "present") == "present"
    ]
    # Multiple identical occurrences are not contradictory.
    unique = {(f.get("fact_value"), f.get("fact_unit")) for f in values}
    if len(unique) != 1:
        return None
    try:
        actual = values[0]
        expected_unit = predicate.get("unit")
        value = _number(actual["fact_value"])
        if expected_unit is not None:
            actual_unit = actual.get("fact_unit", "").lower()
            expected_unit = expected_unit.lower()
            if actual_unit != expected_unit:
                left, right = UNIT_SCALE.get(actual_unit), UNIT_SCALE.get(expected_unit)
                if not left or not right or left[0] != right[0]:
                    return None
                value *= left[1] / right[1]
        return {
            "lt": operator.lt,
            "le": operator.le,
            "eq": operator.eq,
            "ge": operator.ge,
            "gt": operator.gt,
        }[predicate["operator"]](value, predicate["value"])
    except (KeyError, TypeError, ValueError):
        return None


def evaluate_quality(
    rules: list[dict], facts: list[dict], legacy_checks=True, *, scopes=None
) -> tuple[list[dict], float | None]:
    results = []
    for raw_rule in rules:
        rule = Rule.model_validate(raw_rule).model_dump()
        names = {canonical_name(rule["drug"]), *(canonical_name(n) for n in rule["alternatives"])}
        kind = "procedure" if rule["category"] == "procedure" else "drug"
        scope = "inpatient_exam" if kind == "procedure" else rule["scope"] or "discharge"
        unknown_phase = (
            scopes is not None and kind == "drug" and rule["origin"] == "automatic" and not rule["scope"]
        )
        matching = [
            f
            for f in facts
            if f["fact_type"] == kind
            and canonical_name(f["fact_name"]) in names
            and (scopes is None or unknown_phase or (f.get("scope") or scope) == scope)
            and (
                scopes is None
                or kind != "procedure"
                or rule["origin"] != "automatic"
                or procedure_variant(rule["drug"], f.get("evidence", ""))
                == procedure_variant(rule["drug"], rule["source_text"])
            )
        ]
        if rule["origin"] == "automatic" and not matching and not rule["required"]:
            continue
        present = [f for f in matching if f.get("assertion", "present") == "present"]
        result = {
            "drug": rule["drug"],
            "dosage": rule["dosage"],
            "condition": rule["condition"],
            "source_id": rule["source_id"],
            "source_locator": rule["source_locator"],
            "guideline_version": rule["guideline_version"],
            "source_sha256": rule["source_sha256"],
            "rule_id": rule["rule_id"],
            "source_text": rule["source_text"],
            "source_section": rule["source_section"],
            "source_section_id": rule["source_section_id"],
            "status": "REVIEW_REQUIRED",
            "explanation": "",
            "matched_facts": [f["fact_name"] for f in present],
            "scope": None if unknown_phase else scope,
            "episode_pages": sorted({box["page"] for f in matching for box in f.get("boxes", [])}),
            "target_fact_ids": [f["fact_id"] for f in matching if f.get("fact_id")],
            "actual_values": [
                " ".join(
                    str(v)
                    for v in (
                        f["fact_name"],
                        f.get("fact_value", ""),
                        f.get("fact_unit", ""),
                        f.get("assertion", "present"),
                    )
                    if v
                )
                for f in matching
            ],
            "matched_fact_ids": list(
                dict.fromkeys(
                    f["fact_id"]
                    for f in facts
                    if f.get("fact_id")
                    and (
                        f in matching
                        or any(
                            p and canonical_name(p["fact_name"]) == canonical_name(f["fact_name"])
                            for p in (rule["applies_when"], rule["contraindicated_when"])
                        )
                    )
                )
            ),
        }
        applies = _predicate(rule["applies_when"], facts)
        contraindicated = (
            _predicate(rule["contraindicated_when"], facts) if rule["contraindicated_when"] else False
        )
        if unknown_phase:
            result["explanation"] = "Этап лечения в КР не установлен однозначно."
            compare_dose_for_review(result, rule, present)
        elif scopes is not None and scope not in scopes:
            section = {
                "discharge": "назначений при выписке",
                "inpatient_treatment": "лечения в стационаре",
                "inpatient_exam": "выполненных обследований",
            }[scope]
            result["explanation"] = f"Раздел {section} не определён."
        elif scopes is not None and not re.fullmatch(r"PDF page [1-9]\d*", rule["source_locator"] or ""):
            result["explanation"] = "Точная страница положения в оригинале КР не установлена."
            if kind == "drug":
                compare_dose_for_review(result, rule, present)
        elif applies is False:
            result["status"] = "NOT_APPLICABLE"
            result["explanation"] = "Условие применимости не выполнено."
        elif applies is None or contraindicated is None or rule["review_applicability"]:
            result["explanation"] = (
                rule["preparation_note"] or "Недостаточно данных для проверки условия применения."
            )
            if kind == "drug":
                compare_dose_for_review(result, rule, present)
        elif contraindicated:
            result["status"] = "NON_COMPLIANT" if present else "NOT_APPLICABLE"
            result["explanation"] = "Выявлено условие противопоказания из правила."
        elif not present:
            if any(
                f.get("assertion") == "uncertain" or (kind == "drug" and f.get("assertion") == "planned")
                for f in matching
            ):
                result["explanation"] = "Есть упоминание, но выполнение или назначение не подтверждено."
            else:
                result["status"] = "CATEGORY_MISSING_REQUIRED" if rule["required"] else "NOT_APPLICABLE"
        elif kind == "procedure":
            result["status"] = "COMPLIANT"
        else:
            # Conflicting doses in one document need review, even if one happens to match.
            distinct = {dose_signature(f) for f in present}
            if rule["route"] and any(fact.get("route") != rule["route"] for fact in present):
                result["explanation"] = "Путь введения отсутствует или отличается от указанного в КР."
            elif len(distinct) > 1:
                result["explanation"] = "В тексте несколько схем приёма; требуется выбор актуальной."
            elif (
                rule["origin"] == "automatic"
                and len(
                    {
                        candidate["dosage"]
                        for candidate in rules
                        if candidate.get("origin") == "automatic"
                        and candidate.get("scope") == rule["scope"]
                        and not candidate.get("review_applicability")
                        and canonical_name(candidate["drug"]) in names
                    }
                )
                > 1
            ):
                result["explanation"] = (
                    "В действующих КР найдены разные схемы. Применимость не определена однозначно."
                )
            else:
                result["status"] = _dose_status(present[0], rule["dosage"])
                if rule["dosage"]:
                    result["dose_status"] = result["status"]
                if result["status"] == "REVIEW_REQUIRED":
                    result["explanation"] = "Доза, частота или этап лечения не определены однозначно."
        if not result["explanation"]:
            result["explanation"] = {
                "COMPLIANT": "Найденный факт соответствует формализованному критерию.",
                "NON_COMPLIANT": "Найденное значение не соответствует формализованному ограничению.",
                "CATEGORY_MISSING_REQUIRED": "Обязательное назначение не подтверждено извлечёнными фактами.",
                "NOT_APPLICABLE": "Необязательный критерий не подтверждён документом.",
                "REVIEW_REQUIRED": "Недостаточно данных для однозначной проверки.",
            }[result["status"]]
        results.append(result)

    assessed = [
        r for r in results if r["status"] in {"COMPLIANT", "NON_COMPLIANT", "CATEGORY_MISSING_REQUIRED"}
    ]
    score = (
        round(100 * sum(r["status"] == "COMPLIANT" for r in assessed) / len(assessed), 1)
        if assessed
        else None
    )
    return results, score

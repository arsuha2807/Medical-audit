import operator
import re

from catalog import DRUGS, canonical_name
from schemas import Rule

NUMBER = r"\d+(?:[.,]\d+)?"
DOSE = re.compile(rf"(?P<upper>до\s+)?(?P<low>{NUMBER})(?:\s*[–—-]\s*(?P<high>{NUMBER}))?\s*(?P<unit>мкг|мг|мл|г|mcg|mg|ml|g)\b", re.I)
UNIT_SCALE = {"мг": ("mass", 1), "г": ("mass", 1000), "мкг": ("mass", .001),
              "мл": ("volume", 1), "mg": ("mass", 1), "g": ("mass", 1000),
              "mcg": ("mass", .001), "ml": ("volume", 1)}
LAB_DEPENDENCIES = {"acei_arb": "Калий (K+)", "aldosterone_antagonist": "Калий (K+)", "statin": "ЛПНП"}

def get_rules_for_diagnosis(all_rules_data: dict, diagnosis_code: str) -> list[dict]:
    code = diagnosis_code.upper()
    return all_rules_data.get(code, all_rules_data.get(code.split(".")[0], []))

def _number(value):
    return float(str(value).replace(",", "."))

def _dose_status(fact: dict, expected: str) -> str:
    constraints = list(DOSE.finditer(expected))
    if len(constraints) != 1 or not fact.get("fact_value"):
        return "REVIEW_REQUIRED"
    unit = UNIT_SCALE.get(fact.get("fact_unit", "").lower())
    match = constraints[0]
    target = UNIT_SCALE[match["unit"].lower()]
    if not unit:
        return "REVIEW_REQUIRED"
    if unit[0] != target[0]:
        return "NON_COMPLIANT"
    try:
        actual = _number(fact["fact_value"]) * unit[1] / target[1]
        low = 0 if match["upper"] else _number(match["low"])
        high = _number(match["high"] or match["low"])
    except (ValueError, TypeError):
        return "REVIEW_REQUIRED"
    if not low <= actual <= high:
        return "NON_COMPLIANT"
    frequency = re.search(r"(\d+)\s*раз(?:а)?\s*(?:в\s*)?(?:сутки|сут|день)", expected, re.I)
    if frequency:
        if fact.get("frequency_per_day") is None:
            return "REVIEW_REQUIRED"
        if fact["frequency_per_day"] != float(frequency[1]):
            return "NON_COMPLIANT"
    return "COMPLIANT"

def dosage_in_range(actual_value: str, expected: str, actual_unit: str = "мг") -> bool:
    return _dose_status({"fact_value": actual_value, "fact_unit": actual_unit}, expected) == "COMPLIANT"

def classify_drugs_by_category(facts: list[dict]) -> dict:
    categories = {}
    for fact in facts:
        if fact.get("assertion", "present") != "present":
            continue
        name = canonical_name(fact["fact_name"])
        category = "procedure" if fact["fact_type"] == "procedure" else DRUGS.get(name, (None, []))[0]
        if category:
            categories.setdefault(category, []).append(fact)
    return categories

def _predicate(predicate: dict | None, facts: list[dict]) -> bool | None:
    if not predicate:
        return True
    values = [f for f in facts if canonical_name(f["fact_name"]) == canonical_name(predicate["fact_name"])
              and f.get("assertion", "present") == "present"]
    if len(values) != 1:
        return None
    try:
        value = _number(values[0]["fact_value"])
        return {"lt": operator.lt, "le": operator.le, "eq": operator.eq,
                "ge": operator.ge, "gt": operator.gt}[predicate["operator"]](value, predicate["value"])
    except (KeyError, TypeError, ValueError):
        return None

def evaluate_quality(rules: list[dict], facts: list[dict]) -> tuple[list[dict], float | None]:
    results = []
    for raw_rule in rules:
        rule = Rule.model_validate(raw_rule).model_dump()
        names = {canonical_name(rule["drug"]), *(canonical_name(n) for n in rule["alternatives"])}
        kind = "procedure" if rule["category"] == "procedure" else "drug"
        matching = [f for f in facts if f["fact_type"] == kind and canonical_name(f["fact_name"]) in names]
        present = [f for f in matching if f.get("assertion", "present") == "present"]
        result = {"drug": rule["drug"], "dosage": rule["dosage"], "condition": rule["condition"],
                  "status": "REVIEW_REQUIRED", "explanation": "", "matched_facts": [f["fact_name"] for f in present]}
        applies = _predicate(rule["applies_when"], facts)
        contraindicated = _predicate(rule["contraindicated_when"], facts) if rule["contraindicated_when"] else False
        if applies is False:
            result["status"] = "NOT_APPLICABLE"
        elif applies is None or contraindicated is None or rule["review_applicability"]:
            result["explanation"] = "Недостаточно данных для проверки условия применения."
        elif contraindicated:
            result["status"] = "NON_COMPLIANT" if present else "NOT_APPLICABLE"
            result["explanation"] = "Выявлено условие противопоказания из правила."
        elif not present:
            if any(f.get("assertion") == "uncertain" for f in matching):
                result["explanation"] = "Есть упоминание, но выполнение или назначение не подтверждено."
            else:
                result["status"] = "CATEGORY_MISSING_REQUIRED" if rule["required"] else "NOT_APPLICABLE"
        elif kind == "procedure":
            result["status"] = "COMPLIANT"
        else:
            # Conflicting doses in one document need review, even if one happens to match.
            distinct = {(f.get("fact_value"), f.get("fact_unit"), f.get("frequency_per_day")) for f in present}
            if len(distinct) > 1:
                result["explanation"] = "В тексте несколько схем приёма; требуется выбор актуальной."
            else:
                result["status"] = _dose_status(present[0], rule["dosage"])
                if result["status"] == "REVIEW_REQUIRED":
                    result["explanation"] = "Доза, частота или этап лечения не определены однозначно."
        results.append(result)

    labs = {canonical_name(f["fact_name"]) for f in facts
            if f["fact_type"] == "lab" and f.get("assertion", "present") == "present"}
    required_labs = set()
    for category in classify_drugs_by_category(facts):
        if category in LAB_DEPENDENCIES:
            required_labs.add(LAB_DEPENDENCIES[category])
    if any(canonical_name(f["fact_name"]) == "Варфарин" and f.get("assertion", "present") == "present" for f in facts):
        required_labs.add("МНО")
    for lab in sorted(required_labs - labs):
        results.append({"drug": f"Контроль: {lab}", "dosage": "Наличие результата анализа",
                        "condition": "Лабораторный контроль", "status": "NON_COMPLIANT",
                        "explanation": "Результат анализа не найден.", "matched_facts": []})
    assessed = [r for r in results if r["status"] in {"COMPLIANT", "NON_COMPLIANT", "CATEGORY_MISSING_REQUIRED"}]
    score = round(100 * sum(r["status"] == "COMPLIANT" for r in assessed) / len(assessed), 1) if assessed else None
    return results, score

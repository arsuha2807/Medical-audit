import re
from decimal import Decimal, InvalidOperation

from domain.catalog import canonical_name, normalize
from domain.schemas import Rule

from rules.qualifiers import MENTION_ONLY

NUMBER = r"\d+(?:[.,]\d+)?"
DOSE_UNITS = r"мкг|мг|мл|г|mcg|[µμ]g|mg|ml|g"
DOSE = re.compile(
    rf"(?P<upper>до\s+)?(?P<low>{NUMBER})(?:\s*[–—-]\s*(?P<high>{NUMBER}))?\s*(?P<unit>{DOSE_UNITS})\b",
    re.IGNORECASE,
)
DAILY = re.compile(r"\s*(?:/\s*(?:сут(?:ки)?|день)|в\s+(?:сутки|день))\b", re.IGNORECASE)
FREQUENCY = re.compile(
    r"\s*(\d+)\s*(?:раз(?:а)?|р\.?)\s*(?:(?:в\s*)?(?:сутки|сут|день)|/\s*(?:сутки|сут|день|д))\b",
    re.IGNORECASE,
)
VERIFIED_DOSE = re.compile(
    DOSE.pattern + rf"(?:{DAILY.pattern}|{FREQUENCY.pattern})?(?!\s*[/–—-]|\w)", re.IGNORECASE
)
UNIT_SCALE = {
    "мг": ("mass", 1),
    "г": ("mass", 1000),
    "мкг": ("mass", 0.001),
    "мл": ("volume", 1),
    "mg": ("mass", 1),
    "g": ("mass", 1000),
    "mcg": ("mass", 0.001),
    "µg": ("mass", 0.001),
    "μg": ("mass", 0.001),
    "ml": ("volume", 1),
}


def administration_route(text):
    routes = {
        "intravenous": r"внутривен\w*|(?<!\w)в\s*/\s*в(?!\w)",
        "subcutaneous": r"подкож\w*|(?<!\w)п\s*/\s*к(?!\w)",
        "sublingual": r"сублингв\w*|под\s+язык",
        "oral": r"перораль\w*|внутрь|\bтаблет\w*|\bтабл?\.",
    }
    found = [route for route, pattern in routes.items() if re.search(pattern, text, re.IGNORECASE)]
    return found[0] if len(found) == 1 else None


def _number(value):
    return float(str(value).replace(",", "."))


def dose_signature(fact):
    unit = fact.get("fact_unit", "").lower()
    value = fact.get("fact_value", "")
    if unit in UNIT_SCALE and value:
        dimension, scale = UNIT_SCALE[unit]
        try:
            value = Decimal(str(value).replace(",", ".")) * Decimal(str(scale))
            unit = dimension
        except InvalidOperation:
            pass
    return value, unit, fact.get("frequency_per_day"), fact.get("dose_basis")


def compare_dose_for_review(result, rule, present):
    if not present or len({dose_signature(fact) for fact in present}) != 1:
        return
    expected = rule["dosage"]
    linked = [
        dose for dose in (rule["source_attributes"] or {}).get("dosage", []) if dose.get("link_confirmed")
    ]
    if not expected:
        if len(linked) != 1:
            return
        dose = linked[0]
        source = rule["source_text"]
        end = dose.get("end", 0)
        amount = dose["text"]
        daily = dose.get("basis", "").rstrip(".") in {"сут", "сутки", "день"} if dose.get("basis") else False
        if dose.get("basis") and not daily:
            return
        if not daily and (
            DAILY.match(source[end:])
            or re.search(r"\bв\s+суточной\s+дозе\s*$", source[: dose.get("start", 0)], re.IGNORECASE)
        ):
            daily = True
        if daily and not DAILY.search(amount):
            amount += " в сутки"
        frequency = dose.get("frequency_text")
        if daily and frequency:
            return
        expected = " ".join(part for part in (amount, frequency) if part)
    if not VERIFIED_DOSE.fullmatch(expected):
        return
    for dose in linked:
        if (
            dose.get("numeric_ambiguous")
            or dose.get("compound_values")
            or dose.get("alternative_values")
            or dose.get("interval_hours_low")
            or dose.get("schedule_text")
            or (dose.get("frequency_low") is not None and not FREQUENCY.search(expected))
        ):
            return
    result["dosage"] = expected
    result["dose_status"] = _dose_status(present[0], expected)
    result["dose_reference"] = True
    if result["dose_status"] == "REVIEW_REQUIRED":
        fact = present[0]
        if not fact.get("fact_value"):
            result["dose_note"] = "В эпикризе не распознана доза."
        elif (DAILY.search(expected) or FREQUENCY.search(expected)) and not (
            fact.get("frequency_per_day") or fact.get("dose_basis")
        ):
            result["dose_note"] = "В эпикризе не указана кратность приёма за сутки."
        else:
            result["dose_note"] = "Единицы или режим приёма в эпикризе и КР нельзя сопоставить."


def compare_prescription_doses(rules, prescriptions):
    """Compare every documented prescription with source-linked doses of its drug."""
    confirmed = [fact for fact in prescriptions if fact.get("assertion") == "present"]
    comparisons = []
    explicit = [rule for rule in rules if rule.get("dosage")]
    rules = explicit or rules
    for raw in rules:
        rule = Rule.model_validate(raw).model_dump()
        if rule["origin"] == "automatic" and any(
            canonical_name(fact["fact_name"]) != canonical_name(rule["drug"]) for fact in prescriptions
        ):
            continue
        if not re.fullmatch(r"PDF page [1-9]\d*", rule["source_locator"] or ""):
            continue
        if rule["origin"] == "automatic" and MENTION_ONLY.search(rule["source_text"]):
            continue
        linked = [
            dose for dose in (rule["source_attributes"] or {}).get("dosage", []) if dose.get("link_confirmed")
        ]
        if any(dose.get("phase") in {"initial", "target", "loading", "maximum"} for dose in linked):
            continue
        rows = []
        for fact in confirmed:
            row = {}
            compare_dose_for_review(row, rule, [fact])
            if row:
                rows.append(row)
        if not rows:
            continue
        statuses = {row["dose_status"] for row in rows}
        status = (
            "NON_COMPLIANT"
            if "NON_COMPLIANT" in statuses
            else "COMPLIANT"
            if statuses == {"COMPLIANT"} and len(confirmed) == len(prescriptions)
            else "REVIEW_REQUIRED"
        )
        comparisons.append(
            {
                "rule_id": rule["rule_id"],
                "dosage": rows[0]["dosage"],
                "dose_status": status,
                "dose_note": next((row["dose_note"] for row in rows if row.get("dose_note")), None),
            }
        )
    signatures = {
        DAILY.sub(" в сутки", re.sub(r"\s*[-–—]\s*", "-", normalize(row["dosage"]))) for row in comparisons
    }
    if len(signatures) != 1:
        return None
    result = comparisons[0]
    return result


def _dose_status(fact: dict, expected: str) -> str:
    constraints = list(DOSE.finditer(expected))
    if len(constraints) != 1 or not fact.get("fact_value"):
        return "REVIEW_REQUIRED"
    unit = UNIT_SCALE.get(fact.get("fact_unit", "").lower())
    match = constraints[0]
    tail = expected[match.end() :]
    expected_daily = bool(DAILY.match(tail))
    actual_daily = fact.get("dose_basis") == "daily"
    if (actual_daily and not expected_daily) or (tail.lstrip().startswith("/") and not expected_daily):
        return "REVIEW_REQUIRED"
    target = UNIT_SCALE[match["unit"].lower()]
    if not unit:
        return "REVIEW_REQUIRED"
    if unit[0] != target[0]:
        return "REVIEW_REQUIRED"
    try:
        actual = _number(fact["fact_value"]) * unit[1] / target[1]
        if expected_daily and not actual_daily:
            if not fact.get("frequency_per_day"):
                return "REVIEW_REQUIRED"
            actual *= fact["frequency_per_day"]
        low = 0 if match["upper"] else _number(match["low"])
        high = _number(match["high"] or match["low"])
    except (ValueError, TypeError):
        return "REVIEW_REQUIRED"
    if actual < 0 or not low <= actual <= high:
        return "NON_COMPLIANT"
    frequency = FREQUENCY.search(expected)
    if frequency:
        if fact.get("frequency_per_day") is None:
            return "REVIEW_REQUIRED"
        if fact["frequency_per_day"] != float(frequency[1]):
            return "NON_COMPLIANT"
    return "COMPLIANT"

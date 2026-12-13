import re

from domain.drugs import class_mentions, drug_mentions
from rules.doses import administration_route

from guidelines.grammar import PATTERNS, QUANTITY, ROUTES


def numeric(value):
    value = value.replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if "/" in value:
        numerator, denominator = value.split("/")
        return float(numerator) / float(denominator) if float(denominator) else None
    return float(value)


def source_route(text):
    for route, pattern in ROUTES.items():
        if re.search(pattern, text, re.IGNORECASE):
            return route
    return administration_route(text)


def dose_bridge(text):
    """Allow annotations and dosing words, never an intervening medication or subject."""

    def annotation(match):
        value = match.group()
        if (
            drug_mentions(value)
            or class_mentions(value)
            or QUANTITY.search(value)
            or re.search(PATTERNS["unknown_subject"], value, re.IGNORECASE)
        ):
            return value
        return ""

    text = re.sub(r"\([^)]*\)", annotation, text)
    text = re.sub(r"\[[\d,; –—-]+\]", "", text)
    text = re.sub(r"[\s*#®():–—\-.,]+", " ", text).strip()
    words = PATTERNS["bridge_word"]
    return not text or bool(re.fullmatch(rf"{words}(?:\s+{words})*", text, re.IGNORECASE))


def quantity_kind(match, text, context=""):
    unit, basis = match["unit"].lower(), re.sub(r"[\s^]+", "", match["basis"]).lower()
    left, right = text[max(0, match.start() - 90) : match.start()], text[match.end() : match.end() + 45]
    if unit == "г" and not basis and re.fullmatch(PATTERNS["year"], match["low"]) and not match["high"]:
        return "year"
    if re.match(PATTERNS["measurement_unit"], right, re.IGNORECASE) or basis in {
        "/л",
        "/дл",
        "/мл",
        "/г",
        "/ммоль",
        "/м2",
        "/м²",
        "/100г/мин",
        "/100г",
        "/мин/м2",
        "/мин/м²",
    }:
        dose_context = re.search(PATTERNS["dose_context"], left[-45:], re.IGNORECASE) or drug_mentions(
            left[-80:]
        )
        if not dose_context or basis not in {"/м2", "/м²"}:
            return "measurement"
    if re.search(PATTERNS["resolution"], left, re.IGNORECASE):
        return "measurement"
    if unit in {"мл", "л"} and re.search(PATTERNS["volume_measurement"], left, re.IGNORECASE):
        return "measurement"
    if unit in {"мл", "л"} and basis == "/мин" and re.search(PATTERNS["flow_rate"], text, re.IGNORECASE):
        return "measurement"
    if (
        unit in {"мл", "л"}
        and basis == "/мин"
        and re.search(PATTERNS["clearance_short"], text, re.IGNORECASE)
    ):
        return "measurement"
    if (
        unit in {"мл", "л"}
        and basis == "/мин"
        and re.search(PATTERNS["clearance"], context, re.IGNORECASE)
        and not drug_mentions(text)
    ):
        return "measurement"
    if (
        re.match(PATTERNS["area"], right, re.IGNORECASE)
        or re.search(PATTERNS["creatinine"], left, re.IGNORECASE)
        and re.match(PATTERNS["per_day"], right, re.IGNORECASE)
    ):
        return "measurement"
    if (
        unit in {"мл", "л"}
        and re.search(PATTERNS["drainage"], left, re.IGNORECASE)
        and not re.search(PATTERNS["dilution"], left, re.IGNORECASE)
    ):
        return "measurement"
    if re.search(PATTERNS["excretion"], left, re.IGNORECASE) or (
        unit in {"мл", "л"}
        and re.search(PATTERNS["imaging"], text, re.IGNORECASE)
        and not re.search(PATTERNS["infusion"], left[-35:], re.IGNORECASE)
    ):
        return "measurement"
    if match["unit"] == "G" and re.search(PATTERNS["gauge"], text, re.IGNORECASE):
        return "device"
    if unit == "мл" and (
        re.search(PATTERNS["oxygen"], text, re.IGNORECASE)
        and basis == "/кг/мин"
        or re.match(PATTERNS["vial"], right, re.IGNORECASE)
    ):
        return "measurement"
    if re.match(PATTERNS["nutrition"], right, re.IGNORECASE):
        return "nutrition"
    return "dose"

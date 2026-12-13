import re

from domain.catalog import PROCEDURE_ALIASES, alias_pattern, normalize
from domain.drugs import drug_mentions

from rules.doses import DAILY, VERIFIED_DOSE, _dose_status, _number
from rules.qualifiers import MENTION_ONLY, RECOMMENDS

PROCEDURE_PATTERN = alias_pattern(PROCEDURE_ALIASES)


def procedure_variant(name, text):
    if name not in {"ЭКГ", "ЭхоКГ"}:
        return None
    if name == "ЭКГ" and re.search(r"холтер|мониторировани\w*\s+ЭКГ", text, re.IGNORECASE):
        return "monitoring"
    if re.search(
        r"стресс|нагрузоч|с\s+(?:физическ\w*\s+|фармакологическ\w*\s+)?нагрузк|чреспищеводн",
        text,
        re.IGNORECASE,
    ):
        return "stress"
    return "standard"


def recommends_examination(name, text):
    variant = procedure_variant(name, text)
    return any(
        RECOMMENDS.search(sentence)
        and not MENTION_ONLY.search(sentence)
        and any(
            PROCEDURE_ALIASES[normalize(match.group())] == name
            for match in PROCEDURE_PATTERN.finditer(sentence)
        )
        and procedure_variant(name, sentence) == variant
        for sentence in re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z])", text)
    )


def recommends_medication(rule, name):
    if rule.get("origin", "manual") == "manual" and not rule.get("review_applicability"):
        return True
    text = rule["source_text"]
    if MENTION_ONLY.search(text):
        return False
    for action in RECOMMENDS.finditer(text):
        suffix = text[action.end() :]
        examples = re.match(
            r"\s+(?:назнач\w*|примен\w*|использ\w*)\s+[^().;\n]{1,80}\(([^()]+)\)", suffix, re.IGNORECASE
        )
        if examples:
            terms = [canonical for _, canonical in drug_mentions(examples[1])]
            remainder = examples[1]
            for mention, _ in reversed(drug_mentions(examples[1])):
                remainder = remainder[: mention.start()] + remainder[mention.end() :]
            if name in terms and re.fullmatch(
                r"(?:[\s,#*]|\bили\b|\bлибо\b|\bи\b)*", remainder, re.IGNORECASE
            ):
                return True
        for mention, drug in drug_mentions(suffix):
            if drug != name:
                continue
            bridge = suffix[: mention.start()]
            if re.fullmatch(
                r"[\s#*]*(?:(?:назнач\w*|при[её]м\w*|примен\w*|использ\w*|"
                r"введ\w*|рассмотреть|возможность|продолж\w*|добав\w*|длительн\w*|"
                r"пероральн\w*|подкожн\w*|внутривенн\w*|всем\s+(?:пациентам|больным))"
                r"[\s#*]+)*",
                bridge,
                re.IGNORECASE,
            ):
                return True
    return False


def table_reference(rule, mentions):
    """Compare columns separately. A target is not an upper bound or a starting dose."""
    attrs = rule.get("source_attributes") or {}
    if rule.get("origin") != "automatic" or not rule.get("source_id"):
        return
    doses = attrs.get("dosage", [])
    if not doses or not all(
        d.get("link_confirmed") and d.get("link_method") == "table_subject" and d.get("column_header")
        for d in doses
    ):
        return
    title = next(
        (s for s in reversed(attrs.get("context", [])) if re.match(r"Таблица\s+\d", s, re.IGNORECASE)), ""
    )
    lines = []
    for dose in doses:
        header = dose["column_header"].strip(" :")
        daily = bool(DAILY.search(dose["text"]) or re.search("суточн", header, re.IGNORECASE))
        expected = dose["text"]
        if daily and not DAILY.search(expected):
            expected += " в сутки"
        if dose.get("frequency_text"):
            expected += " " + dose["frequency_text"]
        if (
            not VERIFIED_DOSE.fullmatch(expected)
            or daily
            and dose.get("frequency_text")
            or any(
                dose.get(k)
                for k in (
                    "numeric_ambiguous",
                    "compound_values",
                    "alternative_values",
                    "interval_hours_low",
                    "schedule_text",
                    "shared_with",
                )
            )
            or not re.fullmatch(
                r"(?:начальная|стартовая|целевая|суточная|максимальная) доза", header, re.IGNORECASE
            )
        ):
            return
        maximum = dose.get("phase") == "maximum"
        if maximum and (dose.get("frequency_text") or dose.get("low") != dose.get("high")):
            return
        observations = []
        for fact in mentions:
            if fact["assertion"] != "present" or not fact.get("fact_value"):
                continue
            if rule.get("route") and fact.get("route") and rule["route"] != fact["route"]:
                continue
            status = _dose_status(fact, ("до " if maximum else "") + expected)
            if status == "REVIEW_REQUIRED":
                continue
            amount = fact["fact_value"]
            if daily and fact.get("dose_basis") != "daily":
                amount = f"{_number(amount) * fact['frequency_per_day']:g}"
            value = f"{amount} {fact['fact_unit']}".replace(".", ",") + ("/сут" if daily else "")
            if dose.get("frequency_text"):
                value += f" × {fact['frequency_per_day']:g} раз/сут"
            if maximum:
                verdict = "не превышает максимум" if status == "COMPLIANT" else "превышает максимум"
            else:
                verdict = "совпадает" if status == "COMPLIANT" else "отличается"
            observations.append(f"{value} — {verdict}")
        if observations:
            lines.append(f"{header} по КР {expected}. " + ", ".join(dict.fromkeys(observations)))
    if lines:
        return {"table_title": title, "table_comparisons": lines}

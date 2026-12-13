import re

from guidelines.grammar import (
    CLAUSE,
    CONTRAINDICATION,
    DURATION,
    FREQUENCY,
    INTERVAL,
    NUMBER,
    PATTERNS,
    PHASE,
    QUANTITY,
    SCHEDULE,
)
from guidelines.linking import DoseLinker
from guidelines.quantities import numeric, quantity_kind, source_route
from guidelines.schema import SourceAttributes, SourceDose


def extract_attributes(text, drug, category, *, header="", table=False, context=(), entity_type="drug"):
    result = SourceAttributes(
        drug=drug,
        category=category,
        source_text=text,
        context=list(context),
        table_header=header,
        entity_type=entity_type,
    )
    linker = DoseLinker(result, table)
    cells, headers = linker.cells, linker.headers
    names, mentions = linker.names, linker.mentions
    quantities = list(QUANTITY.finditer(text))
    result.name_evidence = list(dict.fromkeys(match.group() for match, name in mentions if name == drug))
    result.atc_codes = sorted(set(re.findall(PATTERNS["atc"], text)))
    extract_adjustments(result, text)
    for index, match in enumerate(quantities):
        alternative = re.search(rf"(?<![\w/.,])({NUMBER})\s*(или|либо|\+)\s*$", text[: match.start()])
        quantity_start = alternative.start() if alternative else match.start()
        nearest = linker.nearest(match)
        column = text[: match.start()].count("|")
        heading = headers[column].strip() if table and column < len(headers) else ""
        left = quantities[index - 1].end() if index else 0
        right = quantities[index + 1].start() if index + 1 < len(quantities) else len(text)
        if nearest:
            left = max(left, nearest[0].start())
            right = min(
                [
                    right,
                    *[m.start() for m, name in mentions if m.start() >= match.end() and name != nearest[1]],
                ]
            )
        region = text[left:right] if not table else cells[column]
        prefix = (
            text[left : match.start()]
            if not table
            else cells[column][: max(0, match.start() - (sum(len(c) + 1 for c in cells[:column])))]
        )
        phase_text = heading or prefix
        phases = [phase for phase, pattern in PHASE.items() if re.search(pattern, phase_text, re.IGNORECASE)]
        suffix = text[match.end() : right].split("|")[0]
        frequency_values, frequency, interval = parse_schedule(suffix)
        parsed = parse_values(match, result.issues)
        if parsed is None:
            continue
        low, high, compound, ambiguous = parsed
        limit = re.sub(r"\s+", " ", match["limit"] or "").lower()
        kind = quantity_kind(match, text, header)
        if kind != "dose":
            result.measurements.append(
                {
                    "text": match.group().strip(),
                    "kind": kind,
                    "start": match.start() + len(match.group()) - len(match.group().lstrip()),
                    "end": match.end(),
                }
            )
            continue
        linked_name, link_method, shared_with = linker.link(
            match, quantity_start, nearest, heading, column, compound
        )
        alternative_values = (
            [numeric(alternative[1]), low]
            if alternative and alternative[2] != "+" and low is not None
            else []
        )
        if alternative and alternative[2] == "+":
            compound = [numeric(alternative[1]), low]
            low, high = None, None
            ambiguous = True
        dose = SourceDose(
            text=text[quantity_start : match.end()].strip(),
            low=min(alternative_values) if alternative_values else low,
            high=max(alternative_values) if alternative_values else high,
            unit=match["unit"].lower(),
            alternative_values=alternative_values,
            numeric_ambiguous=ambiguous or bool(compound),
            compound_values=compound,
            activity=match["activity"],
            basis=re.sub(r"[\s^]+", "", match["basis"]).replace("\\", "/").lstrip("/") or None,
            comparator=comparator(match, limit, alternative_values),
            phase=phases[0] if len(phases) == 1 else None,
            frequency_low=frequency_values[0],
            frequency_high=frequency_values[1],
            interval_hours_low=numeric(interval[1]) if interval else None,
            interval_hours_high=numeric(interval[2] or interval[1]) if interval else None,
            frequency_text=frequency.group() if frequency else (interval.group() if interval else None),
            schedule_text=[m.group() for m in SCHEDULE.finditer(suffix)],
            condition=[m.group().strip() for m in CLAUSE.finditer(region)],
            duration=[m.group().strip() for m in DURATION.finditer(suffix)],
            route=source_route(region),
            column_header=heading,
            start=quantity_start
            + len(text[quantity_start : match.end()])
            - len(text[quantity_start : match.end()].lstrip()),
            end=match.end(),
            link_confirmed=linked_name == drug and bool(drug),
            link_method=link_method if linked_name == drug else None,
            shared_with=shared_with,
        )
        if linked_name == drug or (not linked_name and (not names or names == {drug})):
            result.dosage.append(dose)
        elif not linked_name:
            result.unassigned_dosage.append(dose)
        if low is not None and high is not None and low > high:
            result.issues.append("Границы дозы записаны в обратном порядке.")
        if len(phases) > 1:
            result.issues.append("Для дозы не определён единственный этап лечения.")
    annotate_recommendation(result, context, text, names)
    if table and len(headers) != len(cells):
        result.issues.append("Столбцы таблицы требуют проверки соответствия заголовкам.")
    if len(quantities) > 1 and not table:
        result.issues.append("Несколько доз в абзаце: связь дозы, препарата и этапа требует проверки.")
    if any(not dose.link_confirmed for dose in result.dosage):
        result.issues.append("Часть доз не связана с препаратом однозначно.")
    if not result.dosage and category != "procedure":
        result.issues.append("Доза не указана в этом фрагменте.")
    return result.model_dump()


def parse_schedule(suffix):
    frequency = FREQUENCY.search(suffix)
    interval = INTERVAL.search(suffix)
    if not frequency and re.search(PATTERNS["once"], suffix, re.IGNORECASE):
        frequency_values = (1, 1)
    elif not frequency and re.search(PATTERNS["twice"], suffix, re.IGNORECASE):
        frequency_values = (2, 2)
    else:
        frequency_values = (
            (numeric(frequency[1]), numeric(frequency[2] or frequency[1])) if frequency else (None, None)
        )

    return frequency_values, frequency, interval


def annotate_recommendation(result, context, text, names):
    clinical_context = [value for value in context if not re.match(r"^\d[.\s](?!\d)", value)]
    result.condition = list(
        dict.fromkeys(
            match.group().strip() for value in [*clinical_context, text] for match in CLAUSE.finditer(value)
        )
    )
    result.contraindication = list(
        dict.fromkeys(
            match.group().strip()
            for value in [*clinical_context, text]
            for match in CONTRAINDICATION.finditer(value)
        )
    )
    result.duration = [match.group() for match in DURATION.finditer(text)]
    annotated_text = " ".join([text, *context])
    strength = re.search(PATTERNS["strength"], annotated_text, re.IGNORECASE)
    evidence = re.search(PATTERNS["evidence"], annotated_text, re.IGNORECASE)
    european = re.search(PATTERNS["european"], annotated_text, re.IGNORECASE)
    result.recommendation_class = (
        strength[1].upper() if strength else (european[1] + (european[2] or "") if european else None)
    )
    result.evidence_level = evidence[1] if evidence else None
    result.european_class = european[1] + (european[2] or "") if european else None
    if re.search(PATTERNS["alternative"], text, re.IGNORECASE):
        result.alternatives = sorted(names - {result.drug})
    if re.search(PATTERNS["mandatory"], text, re.IGNORECASE):
        result.required = True
    if re.search(PATTERNS["negative"], text, re.IGNORECASE):
        result.required = False


def parse_values(match, issues):
    low = numeric(match["low"])
    high = numeric(match["high"] or match["low"])
    if low is None or high is None:
        issues.append("Некорректная дробь в источнике.")
        return None
    multiplier = match["multiplier"] or ""
    factor = 1
    if multiplier == "млн":
        factor = 1e6
    elif multiplier.startswith("тыс"):
        factor = 1e3
    elif "^" in multiplier:
        factor = 10 ** int(multiplier.split("^")[-1])
    low, high = low * factor, high * factor
    compound = (
        [numeric(value) for value in match["low"].split("/")]
        if "/" in match["low"] and any(numeric(value) > 4 for value in match["low"].split("/"))
        else []
    )
    ambiguous = match["unit"].lower() in {"ме", "ед"} and any(
        re.fullmatch(PATTERNS["ambiguous_activity"], value or "") for value in [match["low"], match["high"]]
    )
    if ambiguous:
        low, high = None, None
        issues.append(
            "В записи единиц активности запятая может обозначать десятичный или тысячный разделитель. Число не интерпретировано."
        )
    if compound:
        low, high = None, None
        issues.append(
            "Составная доза сохранена отдельно от обычной дроби. Требуется сопоставление компонентов."
        )
    return low, high, compound, ambiguous


def extract_adjustments(result, text):
    for adjustment in re.finditer(
        rf"(?P<direction>уменьш\w*|сниз\w*|снижен\w*|увелич\w*)\s+(?:доз\w*\s+)?на\s+(?P<low>{NUMBER})(?:\s*[-–—]\s*(?P<high>{NUMBER}))?\s*%",
        text,
        re.IGNORECASE,
    ):
        result.dose_adjustments.append(
            {
                "text": adjustment.group(),
                "direction": "increase"
                if adjustment["direction"].lower().startswith("увелич")
                else "decrease",
                "low": numeric(adjustment["low"]),
                "high": numeric(adjustment["high"] or adjustment["low"]),
                "unit": "%",
                "start": adjustment.start(),
                "end": adjustment.end(),
            }
        )


def comparator(match, limit, alternatives):
    if alternatives:
        return "one_of"
    if match["high"] and limit == "от":
        return "range"
    return {
        "до": "le",
        "не более": "le",
        "≤": "le",
        "<": "lt",
        "менее": "lt",
        "от": "ge",
        "не менее": "ge",
        "≥": "ge",
        ">": "gt",
        "более": "gt",
    }.get(limit, "range")

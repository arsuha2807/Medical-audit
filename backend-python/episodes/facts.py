import os
import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from domain.catalog import LAB_ALIASES, PROCEDURE_ALIASES, alias_pattern, normalize
from domain.drugs import DRUG_PATTERN
from domain.drugs import SOURCE_ALIASES as DRUG_ALIASES
from models import clinical_ner
from rules.doses import DOSE_UNITS, FREQUENCY, VERIFIED_DOSE, administration_route

NUMBER = r"[-−]?\d+(?:[.,]\d+)?"
DOSE = re.compile(rf"({NUMBER})\s*({DOSE_UNITS})\b", re.IGNORECASE)
TABLETS = re.compile(
    r"(?<![\w.,/])(?:по[ \t]+)?(\d+(?:[.,]\d+)?)(?:[ \t]*/[ \t]*(\d+))?[ \t]*(?:таблет\w*|табл?|т)\b",
    re.IGNORECASE,
)
PROCEDURE_PATTERN = alias_pattern(PROCEDURE_ALIASES)
LAB_PATTERN = alias_pattern(LAB_ALIASES)
BOUNDARY = re.compile(r"\n|[;!?]|(?<!\d)\.(?!\d)|,(?!\d)")
NEGATIVE = re.compile(
    r"\bне\s+(?:\w+\s+){0,3}(?:выполн\w*|провед\w*|назнач\w*|принима\w*)|"
    r"\b(?:отмен\w*|отказ\w*|противопоказ\w*)|\bбез\s+(?:\w+\s+){0,2}приема",
    re.IGNORECASE,
)


def _clause(text, start, end):
    left = max((m.end() for m in BOUNDARY.finditer(text, 0, start)), default=0)
    boundary = BOUNDARY.search(text, end)
    right = boundary.start() if boundary else len(text)
    return text[max(left, start - 120) : min(right, end + 180)], left, right


# Commas and conjunctions are clause boundaries only when they separate two drug mentions.
DRUG_HARD_BOUNDARY = re.compile(
    r"\n|[;!?]|(?<!\d)(?<!\bтаб)(?<!\bтабл)(?<!\bт)(?<!\bр)\.(?!\d)", re.IGNORECASE
)
DRUG_SEPARATOR = re.compile(r",(?!\d)|\s+(?:и|а|но)\s+|\s+[—–-]\s+|:", re.IGNORECASE)
STOP = re.compile(
    r"\b(?:отмен\w*|прекра(?:щ\w*|тил[аи]?|тить)|приостанов\w*|снят[аоы]?|"
    r"исключ[её]н[аоы]?|перестал[аи]?\s+принимать)\b",
    re.IGNORECASE,
)


def _drug_contexts(text, pattern, aliases):
    matches = []
    end = 0
    for match in pattern.finditer(text):
        if match.start() < end:
            continue
        end = match.end()
        group = re.match(r"\s*\(([^()]{1,250})\)", text[end:])
        if group and not DOSE.search(group[1]):
            name = aliases[normalize(match.group())]
            if all(aliases[normalize(alias.group())] == name for alias in pattern.finditer(group[1])):
                end += group.end()
        matches.append((match, end))
    contexts = {}
    for index, (match, end) in enumerate(matches):
        left = max((m.end() for m in DRUG_HARD_BOUNDARY.finditer(text, 0, match.start())), default=0)
        boundary = DRUG_HARD_BOUNDARY.search(text, end)
        right = boundary.start() if boundary else len(text)
        if index and matches[index - 1][1] > left:
            previous_end = matches[index - 1][1]
            separators = list(DRUG_SEPARATOR.finditer(text, previous_end, match.start()))
            prefix = text[left : matches[index - 1][0].start()]
            shared_cancellation = (
                (NEGATIVE.search(prefix) or STOP.search(prefix))
                and re.fullmatch(r"[\s,]*(?:и\s+)?", text[previous_end : match.start()], re.IGNORECASE)
                and not re.match(r"\s+(?:назнач|продолж|возобнов|добав)", text[end:right], re.IGNORECASE)
            )
            if not shared_cancellation:
                left = separators[-1].end() if separators else previous_end
        if index + 1 < len(matches) and matches[index + 1][0].start() < right:
            following = matches[index + 1][0]
            separators = list(DRUG_SEPARATOR.finditer(text, end, following.start()))
            right = separators[-1].start() if separators else following.start()
        context = text[max(left, match.start() - 120) : min(right, end + 180)]
        plural = re.match(
            r"(?:\s*(?:,|\bи\b)\s*[а-яё-]+){1,6}\s+(?:отменены|прекращены|приостановлены|сняты)\b",
            text[end:],
            re.IGNORECASE,
        )
        if plural:
            context = text[left : end + plural.end()]
        contexts[match.start()] = (context, end, right)
    return contexts


def _assertion(context, fact_type):
    context = re.sub(r"\bв\s+плановом\s+порядке\b", "", context, flags=re.IGNORECASE)
    assertion_context = context
    if fact_type == "drug":
        assertion_context = STOP.sub(
            lambda m: "" if re.search(r"\bне\s+$", context[: m.start()], re.IGNORECASE) else m.group(),
            context,
        )
        if STOP.search(assertion_context):
            if re.search(
                r"\b(?:планиру\w*|возможн\w*|рассмотр\w*|если|вопрос об|рекоменд\w*|"
                r"предстоит|предложен\w*|будет|следует|необходимо)\b",
                assertion_context,
                re.IGNORECASE,
            ):
                return "uncertain"
            return "negated"
    if NEGATIVE.search(assertion_context):
        return "negated"
    if re.search(r"\b(?:ранее|в прошлом|анамнез\w*|до госпитализации)\b", context, re.IGNORECASE):
        return "historical"
    if re.search(r"\b(?:план\w*|предстоит|будет\s+провед\w*|будет\s+выполн\w*)\b", context, re.IGNORECASE):
        return "planned"
    if fact_type == "drug" and re.search(
        r"\b(?:или|либо|если|при\s+(?:необходимости|условии))\b", context, re.IGNORECASE
    ):
        return "uncertain"
    if fact_type == "procedure":
        if re.search(r"\b(?:назнач\w*|рекоменд\w*)\b", context, re.IGNORECASE):
            return "planned"
        if not re.search(
            r"выполн\w*|провед\w*|результат\w*|заключение|фв\s*лж|:\s*\S", context, re.IGNORECASE
        ):
            return "uncertain"
    return "present"


def confirm_explicit_prescription(fact, section):
    if not (
        fact.get("model_review")
        and fact["assertion"] == "uncertain"
        and fact.get("fact_value")
        and "dictionary" in fact["methods"]
    ):
        return
    if fact.get("frequency_per_day") and _assertion(fact["evidence"], "drug") == "present":
        fact.update(assertion="present", model_review=False)
        return
    start, end = fact["spans"][0]["start"], fact["spans"][0]["end"]
    prefix = section[section.rfind("\n", 0, start) + 1 : start].strip()
    tail = section[end:].split("\n", 1)[0].strip().rstrip(".")
    tail = re.sub(r"^(?:[:–—-]\s*)?(?:по\s+)?", "", tail, flags=re.IGNORECASE)
    if re.fullmatch(r"(?:[•–—-]|\d+[.)])?", prefix) and VERIFIED_DOSE.fullmatch(tail):
        fact.update(assertion="present", model_review=False)


@lru_cache(maxsize=1)
def _local_gliner():
    if os.getenv("ENABLE_GLINER", "false").lower() != "true":
        return None
    model_dir = Path(os.getenv("GLINER_MODEL_DIR", ""))
    if not os.getenv("GLINER_MODEL_DIR") or not model_dir.is_dir():
        raise RuntimeError("ENABLE_GLINER требует локальный GLINER_MODEL_DIR.")
    from gliner import GLiNER

    return GLiNER.from_pretrained(str(model_dir), local_files_only=True)


def extract_facts_from_text(text: str, source_names=()) -> list[dict]:
    facts = []
    pattern, aliases = DRUG_PATTERN, DRUG_ALIASES
    if source_names:
        extra = {normalize(name): name for name in source_names}
        aliases = extra | DRUG_ALIASES
        pattern = re.compile(DRUG_PATTERN.pattern + "|" + alias_pattern(extra).pattern, re.IGNORECASE)
    drug_contexts = _drug_contexts(text, pattern, aliases)
    for fact_type, matcher, entries in (
        ("drug", pattern, aliases),
        ("procedure", PROCEDURE_PATTERN, PROCEDURE_ALIASES),
        ("lab", LAB_PATTERN, LAB_ALIASES),
    ):
        for match in matcher.finditer(text):
            end = match.end()
            if fact_type == "drug":
                if match.start() not in drug_contexts:
                    continue
                context, end, right = drug_contexts[match.start()]
            else:
                context, _, right = _clause(text, match.start(), end)
            name = entries[normalize(match.group())]
            assertion_context = context
            if fact_type == "drug" and end > match.end():
                group_text = text[match.end() : end]
                if pattern.search(group_text):
                    assertion_context = context.replace(group_text, " ")
            fact = {
                "fact_type": fact_type,
                "fact_name": name,
                "fact_value": "",
                "fact_unit": "",
                "assertion": _assertion(assertion_context, fact_type),
                "evidence": context.strip(),
                "spans": [{"start": match.start(), "end": match.end()}],
                "methods": ["dictionary"],
            }
            tail = text[end : min(right, end + 70)]
            if fact_type == "drug":
                fact["route"] = administration_route(context)
                if fact["assertion"] == "negated" and STOP.search(assertion_context):
                    fact["cancelled"] = True
                read_prescription(fact, tail, end)
            elif fact_type == "procedure":
                fact["fact_value"] = "выполнено" if fact["assertion"] == "present" else fact["assertion"]
            else:
                value = re.match(
                    rf"\s*(?:[:=—-]\s*)?({NUMBER})(?:\s*(%|ммоль/л|мкмоль/л))?", tail, re.IGNORECASE
                )
                if not value:
                    continue
                fact.update(fact_value=value[1].replace(",", "."), fact_unit=value[2] or "")
                fact["spans"].append(
                    {"start": match.end() + value.start(1), "end": match.end() + value.end()}
                )
            if (
                fact.get("cancelled")
                and fact["fact_value"]
                and re.search(
                    r"\b(?:затем|позже|впоследствии|далее|после чего)\s+(?:препарат\s+)?"
                    r"(?:отмен|прекращ|приостанов|снят)",
                    tail,
                    re.IGNORECASE,
                )
            ):
                fact["assertion"] = "present"
            facts.append(fact)
    add_model_evidence(text, facts, drug_contexts)
    for index, fact in enumerate(facts, 1):
        fact["fact_id"] = f"f{index}"
    return facts


def read_prescription(fact, tail, end):
    dose = DOSE.search(tail)
    if dose and not re.fullmatch(
        r"[\s:–—-]*(?:(?:в\s+доз(?:е|ировке)|по|до)\s*)?", tail[: dose.start()], re.IGNORECASE
    ):
        dose = None
    # A range, fraction or stepped prescription cannot serve as one administered dose.
    if dose and not re.search(r"\d\s*[-–—/]\s*$", tail[: dose.start()]) and not DOSE.search(tail, dose.end()):
        fact.update(fact_value=dose[1].replace(",", ".").replace("−", "-"), fact_unit=dose[2].lower())
        fact["spans"].append({"start": end + dose.start(), "end": end + dose.end()})
        daily = re.match(
            r"\s*(?:/\s*(?:сут(?:ки)?|день)|в\s+(?:сутки|день))\b\.?\s*", tail[dose.end() :], re.IGNORECASE
        )
        if daily:
            fact["dose_basis"] = "daily"
            fact["spans"][-1]["end"] += len(daily.group().rstrip())
        elif re.match(r"\s*/", tail[dose.end() :]):
            suffix = re.match(r"\s*/\s*[\w/]+", tail[dose.end() :])
            if suffix:
                fact["fact_unit"] += re.sub(r"\s+", "", suffix.group()).lower()
                fact["spans"][-1]["end"] += suffix.end()
            else:
                fact["fact_unit"] += "/"
        else:
            tablet_mentions = list(TABLETS.finditer(tail))
            if len(tablet_mentions) > 1:
                fact["fact_value"] = ""
            elif tablet_mentions:
                tablets = tablet_mentions[0]
                count = Decimal(tablets[1].replace(",", "."))
                denominator = int(tablets[2]) if tablets[2] else 1
                if count > 0 and denominator in {1, 2, 4, 8}:
                    fact["fact_value"] = format(Decimal(fact["fact_value"]) * count / denominator, "f")
                    fact["spans"].append({"start": end + tablets.start(), "end": end + tablets.end()})
                else:
                    fact["fact_value"] = ""
    frequency = FREQUENCY.search(tail)
    if frequency:
        fact["frequency_per_day"] = float(frequency[1])
        fact["spans"].append({"start": end + frequency.start(), "end": end + frequency.end()})
    else:
        clock = re.search(
            r"\bв\s+((?:[01]?\d|2[0-3]):[0-5]\d(?:\s*,\s*(?:[01]?\d|2[0-3]):[0-5]\d)*)", tail, re.IGNORECASE
        )
        if clock and dose:
            fact["frequency_per_day"] = len(set(re.findall(r"\d{1,2}:\d{2}", clock[1])))
            fact["spans"].append({"start": end + clock.start(), "end": end + clock.end()})


def add_model_evidence(text, facts, drug_contexts):
    use_trained = clinical_ner.enabled()
    if use_trained:
        clinical_ner.reconcile(text, facts)
    model = None if use_trained else _local_gliner()
    if model is not None:
        labels = {"DRUG": "drug", "PROCEDURE": "procedure", "LAB": "lab"}
        dictionaries = {"drug": DRUG_ALIASES, "procedure": PROCEDURE_ALIASES, "lab": LAB_ALIASES}
        # Short overlapping windows reduce boundary loss. Candidates alone never confirm prescriptions.
        for offset in range(0, len(text), 1000):
            chunk = text[offset : offset + 1200]
            for entity in model.predict_entities(chunk, list(labels), threshold=0.6):
                kind = labels.get(str(entity.get("label", "")).upper())
                start, end = entity.get("start"), entity.get("end")
                if (
                    kind is None
                    or not isinstance(start, int)
                    or not isinstance(end, int)
                    or not 0 <= start < end <= len(chunk)
                ):
                    continue
                if chunk[start:end] != entity.get("text"):
                    continue
                name = dictionaries[kind].get(normalize(chunk[start:end]), chunk[start:end].strip())
                start, end = offset + start, offset + end
                matched = [
                    f
                    for f in facts
                    if f["fact_type"] == kind
                    and normalize(f["fact_name"]) == normalize(name)
                    and (
                        any(start < span["end"] and end > span["start"] for span in f["spans"])
                        or any(
                            left <= start < right and left == f["spans"][0]["start"]
                            for left, (_, right, _) in drug_contexts.items()
                        )
                    )
                ]
                if matched:
                    for fact in matched:
                        if "gliner" not in fact["methods"]:
                            fact["methods"].append("gliner")
                    continue
                if kind == "drug" and normalize(chunk[entity["start"] : entity["end"]]) not in DRUG_ALIASES:
                    continue
                facts.append(
                    {
                        "fact_type": kind,
                        "fact_name": name,
                        "fact_value": "",
                        "fact_unit": "",
                        "assertion": "uncertain",
                        "evidence": text[start:end],
                        "spans": [{"start": start, "end": end}],
                        "methods": ["gliner"],
                    }
                )

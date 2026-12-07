import os
import re
from functools import lru_cache
from pathlib import Path

import pymupdf
from catalog import DRUG_ALIASES, PROCEDURE_ALIASES, LAB_ALIASES, alias_pattern, normalize

NUMBER = r"\d+(?:[.,]\d+)?"
DOSE = re.compile(rf"({NUMBER})\s*(мкг|мг|мл|г|mcg|mg|ml|g)\b", re.IGNORECASE)
FREQUENCY = re.compile(r"(\d+)\s*(?:раз(?:а)?|р\.)\s*(?:в\s*)?(?:сутки|сут|день)", re.IGNORECASE)
DRUG_PATTERN = alias_pattern(DRUG_ALIASES)
PROCEDURE_PATTERN = alias_pattern(PROCEDURE_ALIASES)
LAB_PATTERN = alias_pattern(LAB_ALIASES)
BOUNDARY = re.compile(r"\n|[;!?]|(?<!\d)\.(?!\d)|,(?!\d)")
NEGATIVE = re.compile(r"\bне\s+(?:\w+\s+){0,3}(?:выполн\w*|провед\w*|назнач\w*|принима\w*)|"
                      r"\b(?:отмен\w*|отказ\w*|противопоказ\w*)|\bбез\s+(?:\w+\s+){0,2}приема", re.IGNORECASE)

def extract_text_from_pdf(data: bytes, max_pages: int = 200, max_chars: int = 500_000) -> str:
    if not data.startswith(b"%PDF-"):
        raise ValueError("Файл не является PDF.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("PDF защищён паролем.")
            if len(doc) > max_pages:
                raise ValueError(f"PDF содержит больше {max_pages} страниц.")
            parts, size = [], 0
            for page in doc:
                part = page.get_text()
                size += len(part)
                if size > max_chars:
                    raise ValueError("Слишком большой объём текста в PDF.")
                parts.append(part)
    except (pymupdf.FileDataError, pymupdf.EmptyFileError) as error:
        raise ValueError("PDF повреждён или не читается.") from error
    text = "\n".join(parts).strip()
    if not text:
        raise ValueError("PDF не содержит текстового слоя. Нужен OCR или текстовый PDF.")
    return text

def _clause(text, start, end):
    left = max((m.end() for m in BOUNDARY.finditer(text, 0, start)), default=0)
    boundary = BOUNDARY.search(text, end)
    right = boundary.start() if boundary else len(text)
    return text[max(left, start - 120):min(right, end + 180)], left, right

def _assertion(context, fact_type):
    if NEGATIVE.search(context):
        return "negated"
    if re.search(r"\b(?:ранее|в прошлом|анамнез\w*|до госпитализации)\b", context, re.I):
        return "historical"
    if fact_type == "procedure":
        if re.search(r"\b(?:план\w*|назнач\w*|рекоменд\w*|предстоит)\b", context, re.I):
            return "planned"
        if not re.search(r"выполн\w*|провед\w*|результат\w*|заключение|фв\s*лж|:\s*\S", context, re.I):
            return "uncertain"
    return "present"

@lru_cache(maxsize=1)
def _local_gliner():
    if os.getenv("ENABLE_GLINER", "false").lower() != "true":
        return None
    model_dir = Path(os.getenv("GLINER_MODEL_DIR", ""))
    if not os.getenv("GLINER_MODEL_DIR") or not model_dir.is_dir():
        raise RuntimeError("ENABLE_GLINER требует локальный GLINER_MODEL_DIR.")
    from gliner import GLiNER
    return GLiNER.from_pretrained(str(model_dir), local_files_only=True)

def extract_facts_from_text(text: str) -> list[dict]:
    facts, seen = [], set()
    for fact_type, pattern, entries in (
        ("drug", DRUG_PATTERN, DRUG_ALIASES),
        ("procedure", PROCEDURE_PATTERN, PROCEDURE_ALIASES),
        ("lab", LAB_PATTERN, LAB_ALIASES),
    ):
        for match in pattern.finditer(text):
            context, _, right = _clause(text, match.start(), match.end())
            name = entries[normalize(match.group())]
            fact = {"fact_type": fact_type, "fact_name": name, "fact_value": "",
                    "fact_unit": "", "assertion": _assertion(context, fact_type),
                    "evidence": context.strip()}
            tail = text[match.end():min(right, match.end() + 70)]
            if fact_type == "drug":
                next_drug = DRUG_PATTERN.search(tail)
                if next_drug:
                    tail = tail[:next_drug.start()]
                dose = DOSE.search(tail)
                if dose:
                    fact.update(fact_value=dose[1].replace(",", "."), fact_unit=dose[2].lower())
                frequency = FREQUENCY.search(tail)
                if frequency:
                    fact["frequency_per_day"] = float(frequency[1])
            elif fact_type == "procedure":
                fact["fact_value"] = "выполнено" if fact["assertion"] == "present" else fact["assertion"]
            else:
                value = re.match(rf"\s*(?:[:=—-]\s*)?({NUMBER})(?:\s*(%|ммоль/л|мкмоль/л))?", tail, re.I)
                if not value:
                    continue
                fact.update(fact_value=value[1].replace(",", "."), fact_unit=value[2] or "")
            key = (fact_type, name, fact["fact_value"], fact["fact_unit"],
                   fact["assertion"], fact.get("frequency_per_day"))
            if key not in seen:
                seen.add(key)
                facts.append(fact)
    model = _local_gliner()
    if model is not None:
        for offset in range(0, len(text), 2500):
            for entity in model.predict_entities(text[offset:offset + 2500], ["DRUG"], threshold=0.6):
                name = DRUG_ALIASES.get(normalize(entity["text"]))
                if name and not any(f["fact_name"] == name for f in facts):
                    facts.append({"fact_type": "drug", "fact_name": name, "fact_value": "",
                                  "fact_unit": "", "assertion": "uncertain",
                                  "evidence": entity["text"]})
    return facts

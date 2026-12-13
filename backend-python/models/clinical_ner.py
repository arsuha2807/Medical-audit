"""Run the locally fine-tuned NER models and reconcile document evidence."""

import os
import re
from functools import lru_cache
from pathlib import Path

from domain.catalog import LAB_ALIASES, PROCEDURE_ALIASES, TERMS, normalize
from domain.drugs import SOURCE_ALIASES
from rules.doses import DOSE_UNITS

PROMPTS = {
    "drug": "drug name",
    "dose": "medication dose quantity",
    "unit": "medication dose unit",
    "frequency": "medication frequency",
    "lab_test": "laboratory test name",
    "lab_result": "laboratory test result with unit",
    "procedure": "medical procedure",
    "allergy": "allergen",
    "diagnosis": "medical diagnosis",
}
KINDS = {"drug": "drug", "procedure": "procedure", "lab_test": "lab"}
ALIASES = {"drug": SOURCE_ALIASES, "procedure": PROCEDURE_ALIASES, "lab": LAB_ALIASES}
ATTACHED_UNIT = re.compile(rf"(?<=\d)(?=(?:{DOSE_UNITS}|мкмоль|ммоль|МЕ|ЕД|IU|табл?|капс)\b)", re.IGNORECASE)


DATE_LIKE = re.compile(
    r"(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}[./](?:19|20)\d{2}|(?:19|20)\d{2}(?=\s*г\.))(?!\d)"
)


def enabled():
    return os.getenv("ENABLE_TRAINED_NER", "false").lower() == "true"


def prepare_text(text):
    pieces = []
    position = [0]
    breaks = {m.start() for m in ATTACHED_UNIT.finditer(text)}
    for index, character in enumerate(text):
        if index in breaks:
            pieces.append(" ")
            position.append(index)
        pieces.append(character)
        position.append(index + 1)
    return "".join(pieces), position


@lru_cache(maxsize=1)
def rubert():
    from safetensors.torch import load_file
    from transformers import AutoConfig, AutoModelForTokenClassification, AutoTokenizer

    path = Path(os.environ["RUBERT_MODEL_DIR"])
    config = AutoConfig.from_pretrained(path, local_files_only=True)
    model = AutoModelForTokenClassification.from_config(config)
    model.load_state_dict(load_file(path / "model.safetensors"))
    model.eval()
    labels = set(model.config.id2label.values())
    if labels != {"O"} | {f"{tag}-{label}" for tag in ("B", "I") for label in PROMPTS}:
        raise RuntimeError("Unexpected RuBERT BIO labels")
    return model, AutoTokenizer.from_pretrained(path, local_files_only=True, use_fast=True)


@lru_cache(maxsize=1)
def verifier():
    from gliner import GLiNER

    return GLiNER.from_pretrained(os.environ["TRAINED_GLINER_MODEL_DIR"], local_files_only=True).eval()


def rubert_predict(texts):
    import torch

    model, tokenizer = rubert()
    inputs = tokenizer(texts, padding=True, return_offsets_mapping=True, return_tensors="pt")
    boundaries = inputs.pop("offset_mapping").tolist()
    with torch.inference_mode():
        scores, ids = model(**inputs).logits.softmax(-1).max(-1)
    predictions = []
    for offsets, tags, confidence in zip(boundaries, ids.tolist(), scores.tolist(), strict=True):
        spans = []
        active = []
        for (start, end), tag_id, score in zip(offsets, tags, confidence, strict=True):
            tag = model.config.id2label[tag_id] if start < end else "O"
            prefix, _, label = tag.partition("-")
            if active and (prefix != "I" or label != active[-1][2]):
                if sum(piece[3] for piece in active) / len(active) > 0.70:
                    spans.append((active[0][0], active[-1][1], active[-1][2]))
                active = []
            if tag != "O":
                active.append((start, end, label, score))
        if active and sum(piece[3] for piece in active) / len(active) > 0.70:
            spans.append((active[0][0], active[-1][1], active[-1][2]))
        predictions.append(spans)
    return predictions


def gliner_predict(texts):
    mapping = {prompt: label for label, prompt in PROMPTS.items()}
    return [
        [(item["start"], item["end"], mapping[item["label"]]) for item in row]
        for row in verifier().batch_predict_entities(texts, list(mapping), threshold=0.45)
    ]


def smoke_test():
    sample = [TERMS["ner_sample"]]
    for name, predict in (("RuBERT", rubert_predict), ("GLiNER", gliner_predict)):
        if not any(label == "drug" for _, _, label in predict(sample)[0]):
            raise RuntimeError(f"{name} did not detect the drug in the checkpoint smoke test")
        print(f"{name} checkpoint passed", flush=True)


def windows(text):
    start = 0
    while start < len(text):
        end = min(start + 540, len(text))
        if end < len(text):
            boundary = max(text.rfind(" ", start + 440, end), text.rfind("\n", start + 440, end))
            if boundary > start:
                end = boundary
        yield start, end
        if end == len(text):
            break
        next_start = re.search(r"\s", text[end - 80 : end])
        start = end - 80 + next_start.end() if next_start else end


def overlap(start, end, span):
    return start < span["end"] and span["start"] < end


def collect(predict, text, chunks):
    prepared = [prepare_text(text[start:end]) for start, end in chunks]
    results = []
    for offset in range(0, len(chunks), 4):
        batch = prepared[offset : offset + 4]
        outputs = predict([content for content, _ in batch])
        for (start, _), (_, mapping), spans in zip(chunks[offset : offset + 4], batch, outputs, strict=True):
            results.append({(start + mapping[a], start + mapping[b], label) for a, b, label in spans})
    return results


def matching_fact(text, facts, entity):
    start, end, label = entity
    kind = KINDS[label]
    fragment = text[start:end]
    canonical = ALIASES[kind].get(normalize(fragment), fragment)
    return next(
        (
            fact
            for fact in facts
            if fact["fact_type"] == kind
            and (
                normalize(fact["fact_name"]) == normalize(canonical)
                or kind == "drug"
                and fact["spans"][0]["start"] <= start < end <= fact["spans"][0]["end"]
            )
            and overlap(start, end, fact["spans"][0])
        ),
        None,
    )


def diagnosis_name(fragment):
    for predict in (rubert_predict, gliner_predict):
        names = {
            fragment[start:end].strip(" ,;:.")
            for start, end, label in collect(predict, fragment, [(0, len(fragment))])[0]
            if label == "diagnosis"
        }
        if len(names) == 1:
            return next(iter(names)) or None
    return None


def corroborates(text, fact, entities):
    anchor = any(label in KINDS and matching_fact(text, [fact], (a, b, label)) for a, b, label in entities)
    if not anchor:
        return False
    if fact["fact_type"] != "drug" or not fact["fact_value"]:
        return True
    # Compare against the original dose evidence, before tablet-count conversion.
    if len(fact["spans"]) < 2:
        return False
    dose = fact["spans"][1]
    if any(
        overlap(m.start(), m.end(), dose)
        for m in DATE_LIKE.finditer(text, max(0, dose["start"] - 12), min(len(text), dose["end"] + 12))
    ):
        return False
    return all(
        any(label == field and dose["start"] <= a < b <= dose["end"] for a, b, label in entities)
        for field in ("dose", "unit")
    )


def reconcile(text, facts, primary=rubert_predict, secondary=gliner_predict):
    chunks = list(windows(text))
    predictions = collect(primary, text, chunks)
    ru = set().union(*predictions)
    disputed = [fact for fact in facts if fact["assertion"] == "present" and not corroborates(text, fact, ru)]
    uncovered = [span for span in ru if span[2] in KINDS and not matching_fact(text, facts, span)]
    focus = [fact["spans"][0] for fact in disputed]
    focus.extend({"start": a, "end": b} for a, b, _ in uncovered)
    selected = [chunk for chunk in chunks if any(overlap(*chunk, anchor) for anchor in focus)]
    gl = set().union(*collect(secondary, text, selected)) if selected else set()

    for fact in facts:
        if corroborates(text, fact, ru):
            fact["methods"].append("rubert")
        elif fact in disputed:
            if corroborates(text, fact, gl):
                fact["methods"].append("gliner")
            else:
                fact["assertion"] = "uncertain"
                fact["model_review"] = True

    for start, end, label in sorted(uncovered):
        if matching_fact(text, facts, (start, end, label)):
            continue
        kind = KINDS[label]
        snippet = text[start:end]
        if kind == "drug" and (
            normalize(snippet) not in SOURCE_ALIASES
            or (start > 0 and text[start - 1].isalnum())
            or (end < len(text) and text[end].isalnum())
        ):
            continue
        name = ALIASES[kind].get(normalize(snippet), snippet)
        methods = ["rubert"]
        candidate = {
            "fact_type": kind,
            "fact_name": name,
            "fact_value": "",
            "fact_unit": "",
            "assertion": "uncertain",
            "evidence": snippet,
            "methods": methods,
            "model_review": True,
            "spans": [{"start": start, "end": end}],
        }
        if corroborates(text, candidate, gl):
            methods.append("gliner")
        facts.append(candidate)

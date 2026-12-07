import pytest
from analysis import extract_diagnosis_from_text
from catalog import DRUG_ALIASES, normalize
from fact_extractor import extract_facts_from_text, extract_text_from_pdf
import json
from pathlib import Path

@pytest.mark.parametrize("text,expected", [
    ("Основной диагноз: I10.", "I10"),
    ("Документ без диагноза", None),
    ("Сопутствующий E11.9. Основной диагноз I21.0. Сопутствующие: I10.", "I21.0"),
    ("I21.0 и E11.9", None), ("Main diagnosis: I25.1", "I25.1"),
])
def test_diagnosis_does_not_guess(text, expected):
    assert extract_diagnosis_from_text(text) == expected

def test_negation_cancellation_and_plan_are_preserved():
    facts = extract_facts_from_text("ЭхоКГ не выполнено. Аторвастатин 40 мг отменён. Планируется КАГ.")
    assertions = {f["fact_name"]: f["assertion"] for f in facts}
    assert assertions == {"ЭхоКГ": "negated", "Аторвастатин": "negated", "КАГ": "planned"}

def test_dose_belongs_to_its_drug():
    facts = extract_facts_from_text("Аторвастатин 40 мг; Бисопролол 5 мг.")
    assert [(f["fact_name"], f["fact_value"]) for f in facts] == [("Аторвастатин", "40"), ("Бисопролол", "5")]

def test_large_legitimate_dose_is_not_discarded():
    fact = extract_facts_from_text("Клопидогрел 600 мг.")[0]
    assert fact["fact_value"] == "600"

def test_labs_do_not_take_numbers_from_next_sentence():
    assert extract_facts_from_text("Креатинин не определялся. Аторвастатин 40 мг.")[-1]["fact_type"] == "drug"

def test_lab_values_and_frequency():
    facts = extract_facts_from_text("Апиксабан 5 мг 2 раза в сутки. ЛПНП: 1,5 ммоль/л. ФВ ЛЖ: 35%.")
    assert facts[0]["frequency_per_day"] == 2
    assert facts[1]["fact_value"] == "1.5"
    assert facts[2]["fact_value"] == "35"

def test_all_current_rule_drugs_have_aliases():
    rules = json.loads(Path("backend-python/rules.json").read_text(encoding="utf-8"))
    assert all(normalize(r["drug"]) in DRUG_ALIASES for items in rules.values()
               for r in items if r["category"] != "procedure")

def test_pdf_text_layer(pdf_bytes):
    assert "I25.1" in extract_text_from_pdf(pdf_bytes)

@pytest.mark.parametrize("data", [b"", b"not a pdf", b"%PDF-broken"])
def test_invalid_pdf_is_reported(data):
    with pytest.raises(ValueError):
        extract_text_from_pdf(data)

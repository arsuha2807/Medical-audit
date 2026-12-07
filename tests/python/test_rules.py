import pytest
from rule_engine import dosage_in_range, evaluate_quality, get_rules_for_diagnosis

def rule(name="Ацетилсалициловая кислота", dose="75-100 мг", **kwargs):
    return dict(drug=name, dosage=dose, category="antiplatelet", required=True, **kwargs)

def fact(name="Ацетилсалициловая кислота", dose="75", unit="мг", **kwargs):
    return dict(fact_type="drug", fact_name=name, fact_value=dose, fact_unit=unit, **kwargs)

@pytest.mark.parametrize("actual,expected,unit,valid", [
    ("75", "75-100 мг", "мг", True), ("100", "75–100 мг", "мг", True),
    ("74", "75-100 мг", "мг", False), ("75", "75-100 мг", "г", False),
    ("0.075", "75-100 мг", "г", True), ("75", "75-100 мг", "мл", False),
    ("1.5", "1,0–2,0 мг", "мг", True), ("", "75 мг", "мг", False),
    ("10", "до 10 мг", "мг", True), ("2.5", "до 10 мг", "мг", True),
    ("75", "150–300 мг, затем 75–100 мг", "мг", False),
])
def test_dose_units_ranges_and_uncertainty(actual, expected, unit, valid):
    assert dosage_in_range(actual, expected, unit) is valid

def test_two_required_drugs_are_not_interchangeable():
    results, score = evaluate_quality([rule(), rule("Клопидогрел", "75 мг")], [fact()])
    assert [r["status"] for r in results] == ["COMPLIANT", "CATEGORY_MISSING_REQUIRED"]
    assert score == 50

def test_other_drug_dose_cannot_satisfy_rule():
    results, score = evaluate_quality([rule("Розувастатин", "5 мг")], [fact("Аторвастатин", "5")])
    assert results[0]["status"] == "CATEGORY_MISSING_REQUIRED"

def test_explicit_alternative_is_supported():
    results, _ = evaluate_quality([rule(alternatives=["Клопидогрел"])], [fact("Клопидогрел")])
    assert results[0]["status"] == "COMPLIANT"

def test_frequency_is_checked():
    item = rule("Апиксабан", "5 мг 2 раза в сутки")
    assert evaluate_quality([item], [fact("Апиксабан", "5")])[0][0]["status"] == "REVIEW_REQUIRED"
    assert evaluate_quality([item], [fact("Апиксабан", "5", frequency_per_day=1)])[0][0]["status"] == "NON_COMPLIANT"
    assert evaluate_quality([item], [fact("Апиксабан", "5", frequency_per_day=2)])[0][0]["status"] == "COMPLIANT"

def test_missing_dose_is_not_compliant_or_zero_score():
    results, score = evaluate_quality([rule()], [fact(dose="")])
    assert results[0]["status"] == "REVIEW_REQUIRED"
    assert score is None

def test_conflicting_doses_require_review():
    results, score = evaluate_quality([rule()], [fact(), fact(dose="300")])
    assert results[0]["status"] == "REVIEW_REQUIRED"
    assert score is None

def test_ldl_alias_matches_extractor():
    item = dict(drug="Аторвастатин", dosage="40-80 мг", category="statin", required=True)
    facts = [fact("Аторвастатин", "40"), dict(fact_type="lab", fact_name="ЛПНП", fact_value="1.5", fact_unit="")]
    results, score = evaluate_quality([item], facts)
    assert len(results) == 1
    assert score == 100

def test_inr_check_is_specific_to_warfarin():
    item = dict(drug="Апиксабан", dosage="5 мг", category="anticoagulant", required=True)
    results, _ = evaluate_quality([item], [fact("Апиксабан", "5")])
    assert not any(r["drug"] == "Контроль: МНО" for r in results)

def test_parent_diagnosis_and_unknown():
    rules = {"I25": [rule()]}
    assert get_rules_for_diagnosis(rules, "I25.1") == rules["I25"]
    assert get_rules_for_diagnosis(rules, "Z99.9") == []

def test_conditions_are_evaluated_only_with_evidence():
    item = rule(applies_when={"fact_name": "ФВ ЛЖ", "operator": "lt", "value": 40})
    assert evaluate_quality([item], [fact()])[0][0]["status"] == "REVIEW_REQUIRED"
    lab = dict(fact_type="lab", fact_name="ФВ ЛЖ", fact_value="50", fact_unit="%")
    assert evaluate_quality([item], [fact(), lab])[0][0]["status"] == "NOT_APPLICABLE"
    lab["fact_value"] = "35"
    assert evaluate_quality([item], [fact(), lab])[0][0]["status"] == "COMPLIANT"

def test_contraindication_cannot_be_ignored():
    item = rule(contraindicated_when={"fact_name": "Калий (K+)", "operator": "gt", "value": 5})
    lab = dict(fact_type="lab", fact_name="Калий (K+)", fact_value="6", fact_unit="")
    assert evaluate_quality([item], [fact(), lab])[0][0]["status"] == "NON_COMPLIANT"

@pytest.mark.parametrize("assertion", ["negated", "planned", "historical"])
def test_unperformed_procedure_never_passes(assertion):
    item = dict(drug="ЭхоКГ", dosage="обязательно", category="procedure", required=True)
    finding = dict(fact_type="procedure", fact_name="ЭхоКГ", fact_value="", assertion=assertion)
    assert evaluate_quality([item], [finding])[0][0]["status"] == "CATEGORY_MISSING_REQUIRED"

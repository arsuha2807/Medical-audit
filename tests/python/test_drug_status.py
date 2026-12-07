import pytest

from fact_extractor import extract_facts_from_text


CASES = [
    ("T01", "Назначен Бисопролол 5 мг.", [("Бисопролол", "present")]),
    ("T02", "Бисопролол 5 мг назначен.", [("Бисопролол", "present")]),
    ("T03", "Отменён Бисопролол 5 мг.", [("Бисопролол", "negated")]),
    ("T04", "Бисопролол: приём прекращён.", [("Бисопролол", "negated")]),
]
for separator in (", а ", "; ", " и ", " — ", ": ", ". "):
    for reverse in (False, True):
        clauses = ["Аторвастатин отменён", "Бисопролол назначен"]
        expected = [("Аторвастатин", "negated"), ("Бисопролол", "present")]
        if reverse:
            clauses.reverse()
            expected.reverse()
        CASES.append((f"T{len(CASES) + 1:02}", separator.join(clauses) + ".", expected))
CASES.extend([
    ("T17", "Аторвастатин, отменён; Бисопролол назначен.",
     [("Аторвастатин", "negated"), ("Бисопролол", "present")]),
    ("T18", "Отменён: Аторвастатин; Бисопролол назначен.",
     [("Аторвастатин", "negated"), ("Бисопролол", "present")]),
    ("T19", "Бисопролол не отменён, приём продолжен.", [("Бисопролол", "present")]),
    ("T20", "Бисопролол не отменяли, приём продолжен.", [("Бисопролол", "present")]),
    ("T21", "Аторвастатин 20 мг отменён, Бисопролол 2,5 мг назначен.",
     [("Аторвастатин", "negated"), ("Бисопролол", "present")]),
    ("T22", "Бисопролол 2,5 мг назначен, Аторвастатин 20 мг отменён.",
     [("Бисопролол", "present"), ("Аторвастатин", "negated")]),
])


@pytest.mark.parametrize("case_id,text,expected", CASES, ids=[case[0] for case in CASES])
def test_drug_status(case_id, text, expected):
    facts = extract_facts_from_text(text)
    actual = [(fact["fact_name"], fact["assertion"]) for fact in facts
              if fact["fact_type"] == "drug"]
    assert actual == expected

import json
import re
from pathlib import Path

# Vocabulary identifies terms only. Treatment criteria come from the source documents.
TERMS = json.loads(Path(__file__).with_name("terminology.json").read_text(encoding="utf-8"))
DRUGS = {name: (entry["category"], entry["aliases"]) for name, entry in TERMS["medications"].items()}
PROCEDURES = TERMS["procedures"]
LABS = TERMS["labs"]


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold().replace("ё", "е").strip())


def aliases(entries):
    return {
        normalize(alias): canonical for canonical, names in entries.items() for alias in [canonical, *names]
    }


DRUG_ALIASES = aliases({name: item[1] for name, item in DRUGS.items()})
PROCEDURE_ALIASES = aliases(PROCEDURES)
LAB_ALIASES = aliases(LABS)


def canonical_name(name: str) -> str:
    key = normalize(name)
    return DRUG_ALIASES.get(key, PROCEDURE_ALIASES.get(key, LAB_ALIASES.get(key, name.strip())))


def alias_pattern(entries):
    return re.compile(
        r"(?<!\w)(?:"
        + "|".join(
            re.escape(alias).replace(r"\ ", r"\s+") for alias in sorted(entries, key=len, reverse=True)
        )
        + r")(?!\w)",
        re.IGNORECASE,
    )

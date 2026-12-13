import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from domain.schemas import Rule


@lru_cache(maxsize=2)
def _read_rules(path: str, modified: int):
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or not data:
        raise ValueError("Rule catalog must be a nonempty mapping.")
    for code, rules in data.items():
        if not re.fullmatch(r"[A-Z]\d{2}(?:\.\d{1,2})?", code) or not isinstance(rules, list) or not rules:
            raise ValueError("Invalid diagnosis in catalog.")
        for rule in rules:
            Rule.model_validate(rule)
    return data, hashlib.sha256(raw).hexdigest()[:16]


def load_rules(path: Path):
    return _read_rules(str(path), path.stat().st_mtime_ns)

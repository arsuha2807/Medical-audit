import hashlib
import re
import tomllib
from pathlib import Path

_grammar = Path(__file__).with_suffix(".toml").read_bytes()
GRAMMAR_VERSION = hashlib.sha256(_grammar).hexdigest()[:12]
_config = tomllib.loads(_grammar.decode("utf8"))
PHASE = _config["phases"]
ROUTES = _config["routes"]


def expand_pattern(key, ancestors=()):
    if key in ancestors:
        raise ValueError(f"Циклическая ссылка в грамматике: {key}")
    return re.sub(
        r"@([A-Z_]+)@", lambda m: expand_pattern(m[1].lower(), (*ancestors, key)), _config["patterns"][key]
    )


PATTERNS = {key: expand_pattern(key) for key in _config["patterns"]}
for pattern in (*PATTERNS.values(), *PHASE.values(), *ROUTES.values()):
    re.compile(pattern, re.IGNORECASE)

NUMBER = PATTERNS["number"]
QUANTITY = re.compile(PATTERNS["quantity"], re.IGNORECASE)
FREQUENCY = re.compile(PATTERNS["frequency"], re.IGNORECASE)
INTERVAL = re.compile(PATTERNS["interval"], re.IGNORECASE)
DURATION = re.compile(PATTERNS["duration"], re.IGNORECASE)
SCHEDULE = re.compile(PATTERNS["schedule"], re.IGNORECASE)
CLAUSE = re.compile(PATTERNS["clause"], re.IGNORECASE)
CONTRAINDICATION = re.compile(PATTERNS["contraindication"], re.IGNORECASE)

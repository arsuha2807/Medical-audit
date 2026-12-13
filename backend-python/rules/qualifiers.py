import re

RECOMMENDS = re.compile(
    r"\b(?:рекоменду(?:ется|ются)|рекомендован(?:а|о|ы)?|следует|показан(?:а|о|ы)?|необходимо)\b",
    re.IGNORECASE,
)
MENTION_ONLY = re.compile(
    r"^\s*комментар|\b(?:не\s+(?:рекоменд\w*|следует|показан\w*)|противопоказан\w*)\b", re.IGNORECASE
)

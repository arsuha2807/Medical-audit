import re

from guidelines.attributes import extract_attributes
from guidelines.grammar import PATTERNS, QUANTITY
from guidelines.quantities import quantity_kind


def classify_unassigned(block):
    """Preserve unexplained quantities without inventing a medication."""
    if block.medications or block.classes:
        return None
    text = block.text
    kinds = {quantity_kind(match, text, block.header) for match in QUANTITY.finditer(text)}
    if not kinds:
        return None
    if "dose" not in kinds:
        disposition = ",".join(sorted(kinds))
    elif re.search(PATTERNS["nutrition_context"], text, re.IGNORECASE):
        disposition = "nutrition"
    elif re.search(PATTERNS["procedure_context"], text, re.IGNORECASE) and not re.search(
        PATTERNS["medication_context"], text, re.IGNORECASE
    ):
        disposition = "measurement_or_procedure"
    else:
        disposition = "unresolved"
    attributes = extract_attributes(
        text, "", "unclassified", header=block.header, table=block.table, context=block.context
    )
    if disposition == "unresolved":
        attributes["issues"].append("Наименование препарата не сопоставлено со словарём.")
    return {
        "section_id": block.section["id"],
        "section_title": block.section["title"],
        "disposition": disposition,
        "attributes": attributes,
    }

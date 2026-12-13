import hashlib
import json

from domain.schemas import Rule
from guidelines.catalog import VERSION_ID as ID
from guidelines.importer import ICD

from storage.database import connection


def officially_current(official, checked_at):
    return bool(
        checked_at
        and isinstance(official, dict)
        and official.get("Status") == 0
        and official.get("ApplyStatusCalculated") == 1
    )


def pack_catalog(catalogue):
    """Store each complete rule once, with ordered references from diagnosis codes."""
    records, diagnoses, identities = {}, {}, {}
    for code, rules in catalogue.items():
        references = []
        for rule in rules:
            key = identities.get(id(rule))
            if key is None:
                key = hashlib.sha256(
                    json.dumps(rule, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest()
                identities[id(rule)] = key
                records[key] = rule
            references.append(key)
        diagnoses[code] = references
    return {"schema": "clinical-rules-v1", "records": records, "diagnoses": diagnoses}


def unpack_catalog(snapshot):
    if not isinstance(snapshot, dict):
        raise TypeError("Некорректный снимок правил")
    if "schema" not in snapshot:
        return snapshot
    if (
        snapshot.get("schema") != "clinical-rules-v1"
        or not isinstance(snapshot.get("records"), dict)
        or not isinstance(snapshot.get("diagnoses"), dict)
    ):
        raise ValueError("Неизвестный формат снимка правил")
    records = snapshot["records"]
    for key, rule in records.items():
        digest = hashlib.sha256(
            json.dumps(rule, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        if key != digest:
            raise ValueError("Нарушена целостность положения в снимке")
    catalogue = {}
    for code, references in snapshot["diagnoses"].items():
        if not isinstance(references, list) or any(
            not isinstance(key, str) or key not in records for key in references
        ):
            raise ValueError("Снимок ссылается на отсутствующее положение")
        catalogue[code] = [records[key] for key in references]
    return catalogue


def load_published(version=None):
    with connection() as conn:
        row = (
            conn.execute("SELECT rules, version FROM clinical_rule_sets WHERE version=%s", (version,))
            if version
            else conn.execute("SELECT rules, version FROM clinical_rule_sets ORDER BY id DESC LIMIT 1")
        ).fetchone()
    if row is None:
        if version:
            raise ValueError("Запрошенная версия правил недоступна")
        return {}, None
    catalogue = unpack_catalog(row[0])
    rules = validate_catalog(catalogue) if catalogue else {}
    # The source status is separate from internal approval. Unknown / withdrawn sources
    # cannot authorize new medical analysis, even for an older pinned rules version.
    with connection() as conn:
        statuses = {}
        current_editions = {}
        for source_id, digest, status, official, checked_at in conn.execute(
            "SELECT source_id,sha256,source_status,official_metadata,catalog_checked_at FROM clinical_guidelines"
        ):
            if not officially_current(official, checked_at):
                status = "unverified"
            elif status != "withdrawn":
                status = "official"
            statuses[(source_id, digest)] = status
            if status in {"active", "official"}:
                family, edition = source_id.split("_")
                current_editions[family] = max(current_editions.get(family, 0), int(edition))
        for (source_id, digest), status in list(statuses.items()):
            family, edition = source_id.split("_")
            if int(edition) < current_editions.get(family, 0):
                statuses[(source_id, digest)] = "superseded"
    return active_rules(rules, statuses), row[1]


def active_rules(rules, statuses):
    return {
        code: selected
        for code, items in rules.items()
        if (
            selected := [
                rule
                for rule in items
                if statuses.get((rule.get("source_id"), rule.get("source_sha256"))) in {"active", "official"}
            ]
        )
    }


def validate_catalog(data):
    if not isinstance(data, dict) or not data:
        raise ValueError("Набор правил пуст")
    validated = set()
    for code, rules in data.items():
        seen = set()
        if code != code.upper() or not ICD.fullmatch(code) or not isinstance(rules, list) or not rules:
            raise ValueError(f"Некорректный набор: {code}")
        for raw in rules:
            if id(raw) in validated:
                if raw["rule_id"] in seen:
                    raise ValueError("Идентификатор правила повторяется")
                seen.add(raw["rule_id"])
                continue
            rule = Rule.model_validate(raw)
            if not (
                rule.source_id
                and ID.fullmatch(rule.source_id)
                and rule.source_locator
                and rule.source_text
                and rule.guideline_version == rule.source_id
            ):
                raise ValueError("Не указаны источник, версия или исходный фрагмент")
            if not rule.rule_id or rule.rule_id in seen:
                raise ValueError("Идентификатор правила отсутствует или повторяется")
            seen.add(rule.rule_id)
            validated.add(id(raw))
            from rules.doses import DOSE

            for match in DOSE.finditer(rule.dosage):
                if match["high"] and float(match["low"].replace(",", ".")) > float(
                    match["high"].replace(",", ".")
                ):
                    raise ValueError("Нижняя граница дозы превышает верхнюю")
    return data

import hashlib
import json
import os
import re
from pathlib import Path

import pymupdf
from domain.catalog import DRUG_ALIASES, PROCEDURE_ALIASES, normalize
from domain.schemas import Rule
from storage.database import connection
from storage.versions import (
    officially_current,
    pack_catalog,
    unpack_catalog,
    validate_catalog,
)

from guidelines.catalog import VERSION_ID as ID
from guidelines.catalog import adult_group
from guidelines.importer import clean


def verify_source(conn, code, item, adult_scope_confirmed):
    check_publishable(item)
    rows = conn.execute(
        "SELECT pdf_path,sha256,age_group,source_status,official_metadata,catalog_checked_at FROM clinical_guidelines WHERE source_id=%s AND icd_codes @> %s::jsonb AND (%s::text IS NULL OR sha256=%s)",
        (
            item["source_id"],
            json.dumps([code]),
            item.get("source_sha256"),
            item.get("source_sha256"),
        ),
    ).fetchall()
    locator = re.fullmatch(r"PDF page ([1-9]\d*)", item["source_locator"])
    if len(rows) != 1 or not locator:
        raise ValueError(f"Неоднозначный источник или страница: {code}, {item['source_id']}")
    pdf_path, digest, age_group, status, official, checked_at = rows[0]
    if status != "active" or not officially_current(official, checked_at):
        raise ValueError("Официальная актуальность редакции не подтверждена")
    age = adult_group(age_group)
    if age not in {"adult", "mixed"} or (age == "mixed" and not adult_scope_confirmed):
        raise ValueError("Требуется подтверждение применимости правила для взрослых")
    item["source_sha256"] = digest
    directory = Path(os.getenv("GUIDELINE_DIR", "/var/lib/medaudit/guidelines"))
    path = directory / pdf_path
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Контрольная сумма источника не совпадает")
    with pymupdf.open(path) as doc:
        index = int(locator[1]) - 1
        if (
            index >= len(doc)
            or clean(item["source_text"]).casefold() not in clean(doc[index].get_text()).casefold()
        ):
            raise ValueError("Исходный фрагмент не найден на указанной странице")


def check_publishable(raw):
    rule = Rule.model_validate(raw)
    if rule.review_applicability:
        return
    entries = PROCEDURE_ALIASES if rule.category == "procedure" else DRUG_ALIASES
    if any(normalize(name) not in entries for name in [rule.drug, *rule.alternatives]):
        raise ValueError("Неизвестный движку препарат/процедура: разрешена только экспертная оценка")
    if rule.condition or rule.contraindication or rule.applies_when or rule.contraindicated_when:
        raise ValueError("Условия применимости требуют экспертной оценки до расширения движка")
    if rule.category != "procedure":
        from rules.doses import VERIFIED_DOSE

        if not VERIFIED_DOSE.fullmatch(rule.dosage) or clean(rule.dosage).casefold() not in {
            clean(match.group()).casefold() for match in VERIFIED_DOSE.finditer(rule.source_text)
        }:
            raise ValueError(
                "Укажите полную однозначную дозу из источника с единицей и частотой, если она указана"
            )


def publish_rules(data, reviewed_by, adult_scope_confirmed=False, replace_source=None):
    from psycopg.types.json import Jsonb

    if not reviewed_by.strip():
        raise ValueError("Укажите специалиста, подтвердившего правила")
    rules = validate_catalog(data)
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(78162026)")
        current = conn.execute("SELECT rules FROM clinical_rule_sets ORDER BY id DESC LIMIT 1").fetchone()
        previous = unpack_catalog(current[0]) if current else {}
        if replace_source is not None:
            # This medical review replaces only this guideline family for the selected exact code.
            if not ID.fullmatch(replace_source) or len(rules) != 1:
                raise ValueError("Некорректная замена источника")
            family = replace_source.split("_")[0]
            for code, items in rules.items():
                if any(r["source_id"] != replace_source for r in items):
                    raise ValueError("Черновик содержит другой источник")
                rules[code] = [
                    r for r in previous.get(code, []) if r["source_id"].split("_")[0] != family
                ] + items
            validate_catalog(rules)
        for code, items in rules.items():
            for item in items:
                verify_source(conn, code, item, adult_scope_confirmed)
        # Replacing a code must not silently discard another recommendation for that code.
        for code, items in rules.items():
            previous_sources = {r["source_id"].split("_")[0] for r in previous.get(code, [])}
            new_sources = {r["source_id"].split("_")[0] for r in items}
            if not previous_sources <= new_sources:
                raise ValueError(
                    f"Новый набор {code} не включает все прежние источники; требуется согласованная полная замена"
                )
        combined = {**previous, **rules}
        snapshot = pack_catalog(combined)
        version = hashlib.sha256(
            json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()[:16]
        prior = conn.execute("SELECT version FROM clinical_rule_sets WHERE version=%s", (version,)).fetchone()
        if prior:
            latest = conn.execute(
                "SELECT version FROM clinical_rule_sets ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if latest[0] != version:
                raise ValueError("Эта версия уже архивирована; требуется отдельная операция восстановления")
        else:
            conn.execute(
                "INSERT INTO clinical_rule_sets (version,rules,reviewed_by,published_at) VALUES (%s,%s,%s,now())",
                (version, Jsonb(snapshot), reviewed_by),
            )
    return version

import hashlib
import json
import os
import re
from pathlib import Path

from storage.database import connection
from storage.files import replace_file
from storage.versions import (
    officially_current,
    pack_catalog,
    unpack_catalog,
    validate_catalog,
)

from guidelines.catalog import adult_group
from guidelines.importer import source_url


def save_attributes(pdf, source, title, codes, age, document, rules):
    """Export the same source records used for publication, without any episode data."""

    attributes = document["attribute_extraction"]
    payload = {
        "source_id": source,
        "title": title,
        "icd_codes": codes,
        "age_group": age,
        "approval_year": document.get("approval_year"),
        "retrieved_at": document.get("retrieved_at"),
        "source_url": source_url(source),
        "pdf_sha256": pdf.stem.split("-")[-1],
        "compiler_version": attributes["version"],
        "records": [
            {
                "rule_id": r["rule_id"],
                "section": r["source_section"],
                "locator": r["source_locator"],
                "review_applicability": r["review_applicability"],
                **r["source_attributes"],
            }
            for r in rules
        ],
        "unresolved_fragments": attributes["unresolved_fragments"],
    }
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2).encode()
    digest = hashlib.sha256(data).hexdigest()
    path = pdf.with_suffix(".json")
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        replace_file(path, data)
    return digest


def prepare_automatic_rules():
    """Rebuild a versioned catalogue from original local sources after an administrator sync."""
    from psycopg.types.json import Jsonb

    from guidelines.compiler import COMPILER_VERSION

    directory = Path(os.getenv("GUIDELINE_DIR", "/var/lib/medaudit/guidelines"))
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(78162026)")
        previous = conn.execute(
            "SELECT id,version,rules,reviewed_by FROM clinical_rule_sets ORDER BY id DESC LIMIT 1"
        ).fetchone()
        catalogue, current_sources = {}, set()
        summary = {"sources": 0, "rules": 0, "executable": 0, "diagnoses": 0}
        for row in current_documents(conn):
            rules = compile_source(conn, directory, row)
            current_sources.add((row.source_id, row.sha256))
            summary["sources"] += 1
            summary["rules"] += len(rules)
            summary["executable"] += sum(not rule["review_applicability"] for rule in rules)
            if rules:
                for code in row.icd_codes:
                    catalogue.setdefault(code, []).extend(rules)
        if previous:
            for code, rules in unpack_catalog(previous[2]).items():
                reviewed = [
                    rule
                    for rule in rules
                    if rule.get("origin", "manual") == "manual"
                    and (rule.get("source_id"), rule.get("source_sha256")) in current_sources
                ]
                if reviewed:
                    reviewed_sources = {rule["source_id"] for rule in reviewed}
                    catalogue[code] = [
                        rule for rule in catalogue.get(code, []) if rule["source_id"] not in reviewed_sources
                    ] + reviewed
        validate_catalog(catalogue)
        summary["diagnoses"] = len(catalogue)
        snapshot = pack_catalog(catalogue)
        if previous and previous[2] == snapshot and previous[3] == "automatic:" + COMPILER_VERSION:
            return dict(summary, version=previous[1])
        payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        version = hashlib.sha256((str(previous[0] if previous else 0) + payload).encode()).hexdigest()[:16]
        conn.execute(
            "INSERT INTO clinical_rule_sets (version,rules,reviewed_by,published_at) VALUES (%s,%s,%s,now())",
            (version, Jsonb(snapshot), "automatic:" + COMPILER_VERSION),
        )
        return dict(summary, version=version)


def current_documents(conn):
    """Stream source documents, newest eligible edition first in each family."""
    from psycopg.rows import namedtuple_row

    families = set()
    with conn.cursor(name="guideline_sources", row_factory=namedtuple_row) as cursor:
        cursor.itersize = 1
        cursor.execute("""SELECT source_id, sha256, pdf_path, icd_codes, age_group, document,
                                 official_metadata, catalog_checked_at, source_status,
                                 automatic_rules, compiler_version, title
                          FROM clinical_guidelines
                          ORDER BY split_part(source_id, '_', 1)::integer DESC,
                                   split_part(source_id, '_', 2)::integer DESC,
                                   imported_at DESC, id DESC""")
        for row in cursor:
            family = row.source_id.split("_")[0]
            if family in families or row.source_status == "withdrawn":
                continue
            if not officially_current(row.official_metadata, row.catalog_checked_at):
                continue
            families.add(family)
            if row.document and adult_group(row.age_group) in {"adult", "mixed"}:
                yield row


def compile_source(conn, directory, row):
    from psycopg.types.json import Jsonb

    from guidelines.compiler import COMPILER_VERSION, compile_document

    source, digest, path = row.source_id, row.sha256, row.pdf_path
    document, age = row.document, row.age_group
    if not re.fullmatch(r"\d{1,6}_\d{1,3}-[a-f0-9]{64}\.pdf", path):
        raise ValueError("Некорректный путь оригинала КР")
    data = (directory / path).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Повреждён оригинал КР {source}")
    if (
        row.compiler_version == COMPILER_VERSION
        and isinstance(row.automatic_rules, list)
        and document.get("attribute_extraction", {}).get("version") == COMPILER_VERSION
    ):
        rules = row.automatic_rules
    else:
        rules, audit = compile_document(document, data, source, digest)
        document["attribute_extraction"] = {
            "version": COMPILER_VERSION,
            **audit,
        }
        if adult_group(age) == "mixed":
            for rule in rules:
                rule["review_applicability"] = True
                rule["required"] = False
                rule["preparation_note"] = (
                    "Совместная рекомендация для детей и взрослых: применимость схемы для взрослых не определена однозначно."
                )
    file_hash = save_attributes(directory / path, source, row.title, row.icd_codes, age, document, rules)
    if document["attribute_extraction"].get("file_sha256") != file_hash:
        document["attribute_extraction"]["file_sha256"] = file_hash
        conn.execute(
            "UPDATE clinical_guidelines SET automatic_rules=%s,compiler_version=%s,document=%s "
            "WHERE source_id=%s AND sha256=%s",
            (Jsonb(rules), COMPILER_VERSION, Jsonb(document), source, digest),
        )
    return rules

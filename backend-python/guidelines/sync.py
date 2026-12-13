import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError

from storage.database import connection

from guidelines.catalog import ICD, fetch_catalog
from guidelines.importer import import_one


def retry_source(call, pause=time.sleep):
    for delay in (1, 5, 15, None):
        try:
            return call()
        except HTTPError as error:
            if delay is None or error.code not in {429, 500, 502, 503, 504}:
                raise
            retry = error.headers.get("Retry-After", "") if error.headers else ""
            if retry.isdigit() and int(retry) > 60:
                raise  # Do not ignore a long backoff; next manual run may retry.
            error.close()
            pause(max(delay, int(retry)) if retry.isdigit() else delay)
        except (URLError, TimeoutError):
            if delay is None:
                raise
            pause(delay)


def import_with_retry(identifier, directory, catalogue_entry, importer=import_one, pause=time.sleep):
    return retry_source(lambda: importer(identifier, directory, catalogue_entry), pause)


def refresh_metadata(entries, diagnosis_code=None):
    from psycopg.types.json import Jsonb

    if not entries:
        return
    with connection() as conn:
        # A missing edition is unconfirmed for new checks. Preserve its PDF and previous metadata.
        existing_ids = [item["source_id"] for item in entries]
        if diagnosis_code:
            conn.execute(
                """UPDATE clinical_guidelines SET catalog_checked_at=NULL
                WHERE catalog_checked_at IS NOT NULL AND NOT (source_id=ANY(%s))
                  AND EXISTS (SELECT 1 FROM jsonb_array_elements_text(icd_codes) AS codes(code)
                              WHERE code IN (%s, %s) OR code LIKE %s)""",
                (existing_ids, diagnosis_code, diagnosis_code.split(".")[0], diagnosis_code + ".%"),
            )
        else:
            conn.execute(
                "UPDATE clinical_guidelines SET catalog_checked_at=NULL "
                "WHERE catalog_checked_at IS NOT NULL AND NOT (source_id=ANY(%s))",
                (existing_ids,),
            )
        for item in entries:
            if diagnosis_code and not matches_code(item["icd_codes"], diagnosis_code):
                continue
            conn.execute(
                "UPDATE clinical_guidelines SET official_metadata=%s,catalog_checked_at=now() WHERE source_id=%s",
                (Jsonb(item["official_metadata"]), item["source_id"]),
            )


def matches_code(codes, requested):
    return any(
        code == requested or requested.startswith(code + ".") or code.startswith(requested + ".")
        for code in codes
    )


def synchronize(
    progress, *, diagnosis_code=None, discover=fetch_catalog, importer=import_with_retry, pause=time.sleep
):
    if diagnosis_code and not ICD.fullmatch(diagnosis_code):
        raise ValueError("Поддерживаются коды МКБ-10 класса I00–I99")
    entries = retry_source(discover, pause)
    selected = [
        item
        for item in entries
        if item["eligible"] and (not diagnosis_code or matches_code(item["icd_codes"], diagnosis_code))
    ]
    if not selected:
        raise ValueError("Не найдено подходящих КР. Проверьте код МКБ и формат каталога.")
    result = {
        "total": len(selected),
        "catalog_total": len(entries),
        "catalog_skipped": len(entries) - len(selected),
        "processed": 0,
        "imported": 0,
        "unchanged": 0,
        "skipped": 0,
        "failed": 0,
        "items": [],
        "official_completeness_verified": False,
    }
    progress(result)
    directory = Path(os.getenv("GUIDELINE_DIR", "/var/lib/medaudit/guidelines"))
    for item in selected:
        identifier = item["source_id"]
        try:
            message = importer(identifier, directory, item)
            status = (
                "imported"
                if message.startswith("imported:")
                else "unchanged"
                if message == "unchanged"
                else "skipped"
            )
        except Exception as error:  # noqa: BLE001 - isolate broken editions and count every failure
            status, message = "failed", f"{type(error).__name__}: {str(error)[:250]}"
        result[status] += 1
        result["processed"] += 1
        result["items"].append({"id": identifier, "status": status, "message": message})
        progress(result)
        pause(1)
    if not result["failed"] and not result["skipped"]:
        result["official_completeness_verified"] = not diagnosis_code
        refresh_metadata(entries, diagnosis_code)
    return result

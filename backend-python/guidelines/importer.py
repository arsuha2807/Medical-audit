import hashlib
import re
from urllib.parse import urlencode

import pymupdf
from domain.catalog import DRUGS
from domain.drugs import drug_mentions
from domain.schemas import Rule
from storage.database import connection
from storage.files import replace_file

from guidelines.catalog import API, adult_group, fetch
from guidelines.catalog import VERSION_ID as ID
from guidelines.document import fetch_document

ICD = re.compile(r"(?<![\w])I\d{2}(?:\.\d{1,2})?(?![\w])", re.IGNORECASE)


def source_url(source_id):
    if not ID.fullmatch(source_id):
        raise ValueError("Некорректный идентификатор КР")
    return API + "?" + urlencode({"op": "GetClinrecPdf", "id": source_id})


def clean(text):
    return " ".join(text.split())


def metadata(cover):
    title = re.search(r"Клинические\s+рекомендации\s+(.+?)\s+Кодирование", cover, re.IGNORECASE | re.DOTALL)
    code_block = re.search(
        r"Кодирование(.+?)(?:Возрастная\s+(?:группа|категория)|Год\s+утверждения|Пересмотр|Разработчик|\bID\s*:)",
        cover,
        re.IGNORECASE | re.DOTALL,
    )
    if not title or not code_block:
        raise ValueError("Не распознаны заголовок или поле МКБ-10 титульной страницы")
    codes = sorted(
        {m.group().upper() for m in ICD.finditer(code_block[1].replace("–", " – ").replace("—", " — "))}
    )
    year = re.search(r"Год\s+утверждения(?:\s*\([^)]*\))?\s*:?\s*(20\d\d)", cover, re.IGNORECASE)
    age = re.search(
        r"Возрастная\s+(?:группа|категория)\s*:?\s*(.+?)(?=\s*(?:Год\s+утверждения|Пересмотр|Разработчик|ID\s*:|$))",
        cover,
        re.IGNORECASE | re.DOTALL,
    )
    return {
        "title": clean(title[1]),
        "icd_codes": codes,
        "approval_year": int(year[1]) if year else None,
        "age_group": clean(age[1])[:200] if age else None,
    }


def parse_pdf(data, source_id, catalogue_entry=None):
    if not data.startswith(b"%PDF-"):
        raise ValueError("Источник не вернул PDF")
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or len(doc) == 0 or len(doc) > 1000:
            raise ValueError("Недопустимый PDF источника")
        if catalogue_entry is not None:
            if catalogue_entry["source_id"] != source_id or not catalogue_entry["eligible"]:
                raise ValueError("Редакция не соответствует официальному каталогу")
            meta = {key: catalogue_entry[key] for key in ("title", "icd_codes", "approval_year", "age_group")}
        else:
            meta = metadata(doc[0].get_text())
            if not meta["icd_codes"] or adult_group(meta["age_group"]) not in {"adult", "mixed"}:
                return None
        examples = {}
        drafts = []
        for number, page in enumerate(doc, 1):
            if number == 1:
                continue
            # Preserve complete PDF text blocks and their exact page; mentions remain review-only candidates.
            for block in page.get_text("blocks", sort=True):
                if block[6] != 0:
                    continue
                excerpt = clean(block[4])
                drugs = {drug for _, drug in drug_mentions(excerpt)}
                for drug in sorted(drugs):
                    from rules.doses import DOSE

                    example = {
                        "drug": drug,
                        "page": number,
                        "text": excerpt,
                        "dose_mentions": [m.group() for m in DOSE.finditer(excerpt)],
                    }
                    key = (drug, number, excerpt)
                    if key in examples:
                        continue
                    examples[key] = example
                    drafts.append(
                        Rule(
                            rule_id=f"{source_id}-{len(drafts) + 1}",
                            drug=drug,
                            dosage="",
                            category=DRUGS[drug][0],
                            required=False,
                            condition="",
                            review_applicability=True,
                            source_text=excerpt,
                            source_id=source_id,
                            source_locator=f"PDF page {number}",
                            guideline_version=source_id,
                        ).model_dump()
                    )
        return {**meta, "examples": list(examples.values()), "draft_rules": drafts}


def import_one(source_id, directory, catalogue_entry):
    from psycopg.types.json import Jsonb

    if catalogue_entry["source_id"] != source_id or not catalogue_entry["eligible"]:
        raise ValueError("Редакция не разрешена официальным каталогом")
    url = source_url(source_id)
    data = fetch(url)
    digest = hashlib.sha256(data).hexdigest()
    with connection() as conn:
        existing_row = conn.execute(
            "SELECT document,title,icd_codes,age_group FROM clinical_guidelines WHERE source_id=%s AND sha256=%s",
            (source_id, digest),
        ).fetchone()
    path = directory / f"{source_id}-{digest}.pdf"
    verified = bool(
        existing_row and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest
    )
    document = fetch_document(source_id)
    if verified:
        path.chmod(0o644)
        previous = existing_row[0] or {}
        metadata = tuple(catalogue_entry[field] for field in ("title", "icd_codes", "age_group"))
        if existing_row[1:] == metadata and all(
            previous.get(field) == document.get(field) for field in ("sections", "approval_year")
        ):
            return "unchanged"
    result = parse_pdf(data, source_id, catalogue_entry)
    if result is None:
        return "skipped: outside I00-I99 or age not confirmed"
    result["approval_year"] = document["approval_year"]
    if existing_row:
        with connection() as conn:
            conn.execute(
                """UPDATE clinical_guidelines
                            SET title=%s,icd_codes=%s,age_group=%s,approval_year=%s,document=%s,examples=%s,draft_rules=%s
                            WHERE source_id=%s AND sha256=%s""",
                (
                    result["title"],
                    Jsonb(result["icd_codes"]),
                    result["age_group"],
                    result["approval_year"],
                    Jsonb(document),
                    Jsonb(result["examples"]),
                    Jsonb(result["draft_rules"]),
                    source_id,
                    digest,
                ),
            )
        if verified:
            return f"imported: обновлена редакция {source_id}"
    replace_file(path, data)
    if existing_row:
        return f"imported: восстановлен оригинал {source_id}"
    with connection() as conn:
        conn.execute(
            """INSERT INTO clinical_guidelines
            (source_id, sha256, title, icd_codes, age_group, approval_year, source_url, pdf_path, examples, draft_rules, imported_at, official_metadata, catalog_checked_at,document)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),%s,now(),%s) ON CONFLICT (source_id,sha256) DO NOTHING""",
            (
                source_id,
                digest,
                result["title"],
                Jsonb(result["icd_codes"]),
                result["age_group"],
                result["approval_year"],
                url,
                path.name,
                Jsonb(result["examples"]),
                Jsonb(result["draft_rules"]),
                Jsonb(catalogue_entry["official_metadata"]),
                Jsonb(document),
            ),
        )
    return f"imported: {result['title']} ({', '.join(result['icd_codes'])}). Упоминаний: {len(result['examples'])}"

import multiprocessing
import re
import time
from uuid import uuid4

from fact_extractor import extract_text_from_pdf, extract_facts_from_text
from rule_engine import evaluate_quality, get_rules_for_diagnosis

ICD = re.compile(r"(?<![\w])([A-Z]\d{2}(?:\.\d{1,2})?)(?![\w])", re.I)
KEYWORDS = {
    "I21": ["инфаркт миокарда", "импst"],
    "I50": ["сердечная недостаточность", "хсн"],
    "I10": ["гипертоническая болезнь", "артериальная гипертензия"],
    "I48": ["фибрилляция предсердий", "мерцательная аритмия"],
    "I20": ["стенокардия"],
    "I25": ["хроническая ишемическая болезнь"],
    "E11": ["сахарный диабет 2 типа"],
}

def extract_diagnosis_from_text(text: str) -> str | None:
    marker = re.search(r"основной(?:\s+клинический)?\s+диагноз|основное заболевание|main diagnosis", text, re.I)
    candidate = text
    if marker:
        candidate = text[marker.end():marker.end() + 2500]
        candidate = re.split(r"сопутств\w*|осложнени\w*|анамнез|secondary diagnosis", candidate, maxsplit=1, flags=re.I)[0]
    codes = {m[1].upper() for m in ICD.finditer(candidate)}
    if len(codes) == 1:
        return codes.pop()
    if codes:
        return None
    matches = {code for code, terms in KEYWORDS.items()
               if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", candidate, re.I) for term in terms)}
    return matches.pop() if len(matches) == 1 else None

def analyze_document(data, diagnosis_override, all_rules, rules_version, max_pages, max_chars):
    text = extract_text_from_pdf(data, max_pages, max_chars)
    diagnosis = diagnosis_override or extract_diagnosis_from_text(text)
    if not diagnosis:
        raise ValueError("Основной диагноз не определён однозначно. Укажите код МКБ-10.")
    rules = get_rules_for_diagnosis(all_rules, diagnosis)
    if not rules:
        raise ValueError(f"Нет правил для диагноза {diagnosis}. Резервные назначения не подставляются.")
    facts = extract_facts_from_text(text)
    results, score = evaluate_quality(rules, facts)
    warnings = ["Набор правил является демонстрационным и требует клинической валидации.",
                "Оценка рассчитана только по однозначно проверяемым критериям."]
    if any(r["status"] == "REVIEW_REQUIRED" for r in results):
        warnings.append("Часть критериев требует проверки врачом и исключена из расчёта.")
    return {"analysis_id": str(uuid4()), "diagnosis": diagnosis, "quality_score": score,
            "results": results, "extracted_facts": facts, "warnings": warnings,
            "rules_version": rules_version, "requires_review": True}

def _worker(connection, arguments):
    try:
        connection.send((200, analyze_document(*arguments)))
    except ValueError as error:
        connection.send((422, {"error": str(error)}))
    except Exception:
        connection.send((500, {"error": "Не удалось выполнить анализ документа."}))
    finally:
        connection.close()

def run_analysis(arguments: tuple, timeout: float):
    context = multiprocessing.get_context("spawn")
    receiving, sending = context.Pipe(duplex=False)
    process = context.Process(target=_worker, args=(sending, arguments), daemon=True)
    try:
        process.start()
        sending.close()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if receiving.poll(min(0.1, max(0, deadline - time.monotonic()))):
                try:
                    return receiving.recv()
                except EOFError:
                    return 503, {"error": "Исполнитель анализа завершился аварийно."}
            if not process.is_alive():
                return 503, {"error": "Исполнитель анализа завершился аварийно."}
        return 504, {"error": "Превышено время анализа документа."}
    finally:
        receiving.close()
        sending.close()
        if process.pid is not None:
            process.join(timeout=1)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            process.close()

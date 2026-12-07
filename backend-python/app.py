import hashlib
import hmac
import json
import logging
import os
import re
import threading
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from analysis import run_analysis
from schemas import Rule, AnalysisResponse

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
logger = logging.getLogger(__name__)

class BodyTooLarge(HTTPException):
    def __init__(self):
        super().__init__(413, "Превышен размер запроса.")

class ApiGuard:
    def __init__(self, app, max_body, token):
        self.app, self.max_body, self.token = app, max_body, token

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        if scope["path"].rstrip("/") == "/check_epicrisis" and self.token:
            supplied = headers.get(b"x-audit-token", b"").decode("latin-1")
            if not hmac.compare_digest(supplied, self.token):
                return await JSONResponse({"error": "Доступ к анализатору запрещён."}, status_code=401)(scope, receive, send)
        try:
            length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            return await JSONResponse({"error": "Некорректная длина запроса."}, status_code=400)(scope, receive, send)
        if length > self.max_body:
            return await JSONResponse({"error": "Превышен размер запроса."}, status_code=413)(scope, receive, send)
        received = 0
        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_body:
                raise BodyTooLarge
            return message
        try:
            await self.app(scope, bounded_receive, send)
        except BodyTooLarge:
            await JSONResponse({"error": "Превышен размер запроса."}, status_code=413)(scope, receive, send)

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

def create_app(*, rules_path=None, max_upload_bytes=None, max_concurrent=None, api_token=None, analysis_timeout=None):
    rules_path = Path(rules_path or os.getenv("RULES_PATH", BASE_DIR / "rules.json"))
    limit = int(max_upload_bytes or os.getenv("MAX_UPLOAD_BYTES", 10 * 1024 * 1024))
    capacity = int(max_concurrent or os.getenv("MAX_CONCURRENT_ANALYSES", "2"))
    timeout = float(analysis_timeout or os.getenv("ANALYSIS_TIMEOUT_SECONDS", "60"))
    if min(limit, capacity, timeout) <= 0:
        raise ValueError("Analysis limits must be positive.")
    token = os.getenv("PYTHON_API_TOKEN", "") if api_token is None else api_token
    application = FastAPI(title="Medical Audit", version="2.0")
    application.add_middleware(ApiGuard, max_body=limit + 65536, token=token)
    application.state.slots = threading.BoundedSemaphore(capacity)
    application.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

    @application.get("/", response_class=HTMLResponse)
    def frontend():
        return (BASE_DIR / "static/index.html").read_text(encoding="utf-8")

    @application.get("/health")
    def health():
        try:
            rules, version = load_rules(rules_path)
        except (OSError, ValueError, ValidationError):
            return JSONResponse({"status": "unavailable", "error": "Набор правил недоступен."}, status_code=503)
        return {"status": "ok", "rules_version": version, "diagnoses": sorted(rules)}

    @application.post("/check_epicrisis", response_model=AnalysisResponse)
    def check_epicrisis(file: UploadFile = File(...), diagnosis: str | None = Form(default=None)):
        acquired = False
        try:
            if not file.filename or not file.filename.lower().endswith(".pdf"):
                raise HTTPException(400, "Поддерживаются только PDF.")
            if diagnosis is not None:
                diagnosis = diagnosis.strip().upper()
                if not re.fullmatch(r"[A-Z]\d{2}(?:\.\d{1,2})?", diagnosis):
                    raise HTTPException(422, "Некорректный код МКБ-10.")
            acquired = application.state.slots.acquire(blocking=False)
            if not acquired:
                raise HTTPException(503, "Сервис занят. Повторите запрос позже.", headers={"Retry-After": "5"})
            data = file.file.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(413, "PDF превышает допустимый размер.")
            try:
                rules, version = load_rules(rules_path)
            except (OSError, ValueError, ValidationError):
                raise HTTPException(503, "Набор правил недоступен.")
            arguments = (data, diagnosis, rules, version, int(os.getenv("MAX_PDF_PAGES", "200")),
                         int(os.getenv("MAX_TEXT_CHARS", "500000")))
            status, result = run_analysis(arguments, timeout)
            if status != 200:
                raise HTTPException(status, result["error"])
            return AnalysisResponse.model_validate(result)
        except HTTPException:
            raise
        except Exception:
            logger.error("Analysis request failed", exc_info=False)
            raise HTTPException(500, "Внутренняя ошибка анализа.")
        finally:
            file.file.close()
            if acquired:
                application.state.slots.release()
    return application

app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8001")))

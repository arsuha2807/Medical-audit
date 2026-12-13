import logging
import os
import queue
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from domain.schemas import AnalysisResponse
from dotenv import load_dotenv
from episodes.workers import PersistentAnalyzer, run_analysis
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from api.fixtures import load_rules
from api.guard import ApiGuard

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")
logger = logging.getLogger(__name__)


def create_app(
    *, rules_path=None, max_upload_bytes=None, max_concurrent=None, api_token=None, analysis_timeout=None
):
    fixture = rules_path or os.getenv("RULES_PATH")
    rules_path = Path(fixture) if fixture else None
    limit = int(max_upload_bytes or os.getenv("MAX_UPLOAD_BYTES", "10485760"))
    capacity = int(max_concurrent or os.getenv("MAX_CONCURRENT_ANALYSES", "2"))
    timeout = float(analysis_timeout or os.getenv("ANALYSIS_TIMEOUT_SECONDS", "60"))
    if min(limit, capacity, timeout) <= 0:
        raise ValueError("Analysis limits must be positive.")
    token = os.getenv("PYTHON_API_TOKEN", "") if api_token is None else api_token
    gliner_enabled = rules_path is None or os.getenv("ENABLE_GLINER", "false").lower() == "true"
    model_workers = [PersistentAnalyzer() for _ in range(capacity)] if gliner_enabled else []
    idle_workers = queue.Queue()
    for worker in model_workers:
        idle_workers.put(worker)

    model_ready = False

    @asynccontextmanager
    async def lifespan(_application):
        nonlocal model_ready
        try:
            if use_db and os.getenv("ENABLE_GLINER", "false").lower() != "true":
                raise RuntimeError("GLiNER обязателен для анализа")
            if gliner_enabled:
                from models import clinical_ner

                if clinical_ner.enabled():
                    clinical_ner.smoke_test()
                else:
                    from models.setup import smoke_test

                    smoke_test(Path(os.getenv("GLINER_MODEL_DIR", "/models/gliner")))
                model_ready = True
            yield
        finally:
            for worker in model_workers:
                worker.close()

    application = FastAPI(title="Medical Audit", version="4.0", lifespan=lifespan)
    application.add_middleware(ApiGuard, max_body=limit + 65536, token=token)
    application.state.slots = threading.BoundedSemaphore(capacity)
    use_db = rules_path is None

    def current_rules(version=None):
        if use_db:
            from storage.versions import load_published

            try:
                return load_published(version)
            except Exception as error:
                raise ValueError("Набор правил недоступен.") from error
        data, actual = load_rules(rules_path)
        if version and version != actual:
            raise ValueError("Запрошенная версия недоступна.")
        return data, actual

    @application.get("/live")
    def live():
        return {"status": "ok"}

    @application.get("/health")
    def health():
        if gliner_enabled and not model_ready:
            return JSONResponse({"status": "unavailable", "model_ready": False}, status_code=503)
        if use_db:
            from psycopg import Error as DatabaseError
            from storage.database import connection

            try:
                with connection() as conn:
                    conn.execute("SELECT 1").fetchone()
            except DatabaseError:
                return JSONResponse({"status": "unavailable", "database_ready": False}, status_code=503)
        try:
            rules, version = current_rules()
        except (OSError, ValueError, ValidationError):
            return JSONResponse(
                {"status": "unavailable", "error": "Набор правил недоступен."}, status_code=503
            )
        return {
            "status": "ok",
            "model_ready": model_ready,
            "database_ready": True,
            "analysis_ready": bool(rules),
            "rules_version": version,
            "diagnoses": sorted(rules),
        }

    @application.post("/render_page")
    def render_page(file: Annotated[UploadFile, File()], page: int = Form(...)):
        import pymupdf

        try:
            data = file.file.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(413, "PDF превышает допустимый размер.")
            if not data.startswith(b"%PDF-"):
                raise HTTPException(422, "Файл не является PDF.")
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass or not 1 <= page <= len(doc):
                    raise HTTPException(422, "Страница недоступна.")
                current = doc[page - 1]
                if current.rect.width <= 0 or current.rect.height <= 0:
                    raise HTTPException(422, "Некорректный размер страницы.")
                scale = min(1.7, 1600 / max(current.rect.width, current.rect.height))
                image = current.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
            return Response(image, media_type="image/png", headers={"Cache-Control": "private, no-store"})
        except (pymupdf.FileDataError, pymupdf.EmptyFileError):
            raise HTTPException(422, "PDF повреждён.")
        finally:
            file.file.close()

    @application.post("/check_epicrisis", response_model=AnalysisResponse)
    def check_epicrisis(
        file: Annotated[UploadFile, File()],
        diagnosis: str | None = Form(default=None),
        rules_version: str | None = Form(default=None),
    ):
        acquired = False
        try:
            if not file.filename or not file.filename.lower().endswith(".pdf"):
                raise HTTPException(400, "Поддерживаются только PDF.")
            if diagnosis is not None:
                diagnosis = diagnosis.strip().upper()
                if not re.fullmatch(r"[A-Z]\d{2}(?:\.\d{1,2})?", diagnosis):
                    raise HTTPException(422, "Некорректный код МКБ-10.")
            if rules_version and not re.fullmatch(r"[a-f0-9]{16}", rules_version):
                raise HTTPException(422, "Некорректная версия правил.")
            acquired = application.state.slots.acquire(blocking=False)
            if not acquired:
                raise HTTPException(
                    503, "Сервис занят. Повторите запрос позже.", headers={"Retry-After": "5"}
                )
            data = file.file.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(413, "PDF превышает допустимый размер.")
            try:
                if use_db and rules_version is None:
                    # The job was enqueued before the first publication.
                    rules, version = {}, None
                else:
                    rules, version = current_rules(rules_version)
            except (OSError, ValueError, ValidationError):
                raise HTTPException(503, "Набор правил недоступен.")
            arguments = (
                data,
                diagnosis,
                rules,
                version,
                int(os.getenv("MAX_PDF_PAGES", "200")),
                int(os.getenv("MAX_TEXT_CHARS", "500000")),
                use_db,
            )
            if gliner_enabled:
                worker = idle_workers.get_nowait()
                try:
                    status, result = worker.run(arguments, timeout)
                finally:
                    idle_workers.put(worker)
            else:
                status, result = run_analysis(arguments, timeout)
            if status != 200:
                raise HTTPException(status, result["error"])
            return AnalysisResponse.model_validate(result)
        except HTTPException:
            raise
        except Exception as error:  # noqa: BLE001 - expose only the error class at the HTTP boundary
            logger.error("Analysis request failed (%s)", type(error).__name__)
            raise HTTPException(500, "Внутренняя ошибка анализа.") from None
        finally:
            file.file.close()
            if acquired:
                application.state.slots.release()

    return application


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8001")))

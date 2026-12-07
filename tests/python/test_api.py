import json
from concurrent.futures import ThreadPoolExecutor
import threading

from fastapi.testclient import TestClient
from app import create_app
import app as api_module
from analysis import analyze_document, run_analysis

def inline(arguments, timeout):
    try:
        return 200, analyze_document(*arguments)
    except ValueError as error:
        return 422, {"error": str(error)}

def test_health_and_frontend_work_from_other_directory(api, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with TestClient(api) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/").status_code == 200
        assert client.get("/static/script.js").status_code == 200

def test_real_pdf_process_and_contract(api, pdf_bytes):
    with TestClient(api) as client:
        response = client.post("/check_epicrisis", files={"file": ("report.PDF", pdf_bytes, "application/pdf")})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["diagnosis"] == "I25.1"
        assert len(body["rules_version"]) == 16
        assert body["requires_review"] is True
        assert "episode_id" not in body

def test_token_is_required_when_configured(rules_path, pdf_bytes):
    application = create_app(rules_path=rules_path, api_token="test-token")
    with TestClient(application) as client:
        assert client.post("/check_epicrisis", files={"file": ("report.pdf", pdf_bytes)}).status_code == 401
        assert client.get("/health").status_code == 200

def test_correct_token_and_override(rules_path, pdf_bytes, monkeypatch):
    monkeypatch.setattr(api_module, "run_analysis", inline)
    application = create_app(rules_path=rules_path, api_token="test-token")
    with TestClient(application) as client:
        response = client.post("/check_epicrisis", headers={"X-Audit-Token": "test-token"},
                               data={"diagnosis": "I25"}, files={"file": ("report.pdf", pdf_bytes)})
        assert response.status_code == 200
        assert response.json()["diagnosis"] == "I25"

def test_unknown_diagnosis_never_uses_fallback(api, pdf_bytes, monkeypatch):
    monkeypatch.setattr(api_module, "run_analysis", inline)
    with TestClient(api) as client:
        response = client.post("/check_epicrisis", data={"diagnosis": "Z99.9"}, files={"file": ("x.pdf", pdf_bytes)})
        assert response.status_code == 422

def test_corrupt_rules_fail_closed_and_recover(rules_path):
    application = create_app(rules_path=rules_path)
    original = rules_path.read_text()
    with TestClient(application) as client:
        rules_path.write_text("{broken", encoding="utf-8")
        assert client.get("/health").status_code == 503
        rules_path.write_text(original, encoding="utf-8")
        assert client.get("/health").status_code == 200

def test_missing_rules_is_unavailable(tmp_path):
    with TestClient(create_app(rules_path=tmp_path / "missing.json")) as client:
        assert client.get("/health").status_code == 503

def test_file_size_limit_and_recovery(rules_path):
    with TestClient(create_app(rules_path=rules_path, max_upload_bytes=100)) as client:
        assert client.post("/check_epicrisis", files={"file": ("x.pdf", b"x" * 101)}).status_code == 413
        assert client.get("/health").status_code == 200

def test_body_size_is_limited_without_content_length(rules_path):
    application = create_app(rules_path=rules_path, max_upload_bytes=100)
    body = b'--boundary\r\nContent-Disposition: form-data; name="file"; filename="x.pdf"\r\n\r\n' + b'x' * 70000 + b'\r\n--boundary--\r\n'
    with TestClient(application) as client:
        response = client.post("/check_epicrisis", content=iter([body[:1000], body[1000:]]),
                               headers={"Content-Type": "multipart/form-data; boundary=boundary"})
        assert response.status_code == 413

def test_crashed_analysis_does_not_expose_details_and_releases_slot(api, pdf_bytes, monkeypatch):
    def crash(arguments, timeout):
        raise RuntimeError("private path secret")
    monkeypatch.setattr(api_module, "run_analysis", crash)
    with TestClient(api) as client:
        response = client.post("/check_epicrisis", files={"file": ("x.pdf", pdf_bytes)})
        assert response.status_code == 500
        assert "secret" not in response.text
        monkeypatch.setattr(api_module, "run_analysis", inline)
        assert client.post("/check_epicrisis", files={"file": ("x.pdf", pdf_bytes)}).status_code == 200

def test_concurrency_limit_returns_retry_after_and_recovers(rules_path, pdf_bytes, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    def slow(arguments, timeout):
        entered.set()
        assert release.wait(5)
        return inline(arguments, timeout)
    monkeypatch.setattr(api_module, "run_analysis", slow)
    with TestClient(create_app(rules_path=rules_path, max_concurrent=1)) as client, ThreadPoolExecutor(2) as pool:
        first = pool.submit(client.post, "/check_epicrisis", files={"file": ("x.pdf", pdf_bytes)})
        assert entered.wait(5)
        second = client.post("/check_epicrisis", files={"file": ("x.pdf", pdf_bytes)})
        assert second.status_code == 503
        assert second.headers["retry-after"] == "5"
        release.set()
        assert first.result(timeout=5).status_code == 200

def test_timeout_terminates_worker_and_next_request_succeeds(pdf_bytes, rules_path):
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    args = (pdf_bytes, None, rules, "a" * 16, 200, 500000)
    assert run_analysis(args, 0.001)[0] == 504
    assert run_analysis(args, 10)[0] == 200

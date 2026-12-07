"""Real local HTTP server; never uses a user's documents or database."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

import pymupdf
import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def live_analyzer(tmp_path_factory):
    directory = tmp_path_factory.mktemp("http-contract")
    rules = directory / "rules.json"
    rules.write_text(json.dumps({"I25": [
        {"drug": "Ацетилсалициловая кислота", "dosage": "75-100 мг",
         "category": "antiplatelet", "required": True}
    ]}, ensure_ascii=False), encoding="utf-8")
    with socket.socket() as port_socket:
        port_socket.bind(("127.0.0.1", 0))
        port = port_socket.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env.update(PYTHON_API_TOKEN="integration-test-token", RULES_PATH=str(rules),
               ENABLE_GLINER="false", PYTHONIOENCODING="utf-8",
               MAX_UPLOAD_BYTES="1048576", ANALYSIS_TIMEOUT_SECONDS="15")
    with (directory / "uvicorn.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1",
             "--port", str(port), "--http", "h11"],
            cwd=ROOT / "backend-python", env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    pytest.fail("Analyzer exited: " + (directory / "uvicorn.log").read_text(encoding="utf-8"))
                try:
                    with urlopen(url + "/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.05)
            else:
                pytest.fail("Analyzer did not start within 20 seconds")
            yield url
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


@pytest.fixture
def integration_pdf(tmp_path):
    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40, 40), "Main diagnosis: I25.1\naspirin 75 mg")
        path.write_bytes(pdf.tobytes())
    return path


@pytest.fixture
def php_audit(tmp_path):
    php = shutil.which("php")
    assert php, "Integration tests require PHP on PATH"
    laravel = ROOT / "backend-laravel" / "backend-laravel"
    assert (laravel / "vendor" / "autoload.php").exists(), "Run composer install in the Laravel directory"
    env = os.environ.copy()
    env.update(APP_ENV="testing", APP_DEBUG="false", DB_CONNECTION="sqlite", DB_DATABASE=":memory:",
               DB_URL="", CACHE_STORE="array", SESSION_DRIVER="array", LOG_CHANNEL="stderr",
               APP_CONFIG_CACHE=str(tmp_path / "unused-config-cache.php"))

    def invoke(path, url, token="integration-test-token", diagnosis=None):
        command = [php, str(ROOT / "tests" / "integration" / "audit_service_probe.php"),
                   str(path), url, token, diagnosis or ""]
        result = subprocess.run(command, cwd=laravel, env=env, capture_output=True,
                                encoding="utf-8", timeout=30)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    return invoke

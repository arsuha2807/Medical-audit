import json
import pymupdf
import pytest
from app import create_app

@pytest.fixture
def pdf_bytes():
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 50), "Main diagnosis: I25.1\naspirin 75 mg\natorvastatin 40 mg")
        return doc.tobytes()

@pytest.fixture
def rules_path(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"I25": [
        {"drug": "Ацетилсалициловая кислота", "dosage": "75-100 мг",
         "category": "antiplatelet", "required": True}
    ]}, ensure_ascii=False), encoding="utf-8")
    return path

@pytest.fixture
def api(rules_path):
    return create_app(rules_path=rules_path, api_token="")

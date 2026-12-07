"""No HTTP mocks: Laravel sends multipart over TCP to a real FastAPI process."""
from uuid import UUID

import pytest


def test_laravel_uploads_real_pdf_and_validates_contract(live_analyzer, integration_pdf, php_audit):
    body = php_audit(integration_pdf, live_analyzer)
    assert body["ok"], body
    result = body["analysis"]
    assert result["diagnosis"] == "I25.1"
    assert result["quality_score"] == 100
    assert result["results"][0]["status"] == "COMPLIANT"
    assert result["extracted_facts"][0]["fact_value"] == "75"
    assert result["extracted_facts"][0]["fact_unit"] == "mg"
    assert UUID(result["analysis_id"])
    assert len(result["rules_version"]) == 16
    assert result["requires_review"] is True


def test_laravel_sends_manual_diagnosis(live_analyzer, integration_pdf, php_audit):
    body = php_audit(integration_pdf, live_analyzer, diagnosis="I25")
    assert body["ok"], body
    assert body["analysis"]["diagnosis"] == "I25"


@pytest.mark.parametrize("token", ["", "invalid-token"])
def test_real_service_rejects_missing_or_wrong_token(token, live_analyzer, integration_pdf, php_audit):
    body = php_audit(integration_pdf, live_analyzer, token=token)
    assert body["ok"] is False
    assert "401" in body["error"]


def test_unsupported_diagnosis_has_actionable_error(live_analyzer, integration_pdf, php_audit):
    body = php_audit(integration_pdf, live_analyzer, diagnosis="Z99.9")
    assert body["ok"] is False
    assert "Нет правил" in body["error"]
    assert "Z99.9" in body["error"]


def test_corrupt_pdf_error_and_next_real_upload_recovers(live_analyzer, integration_pdf, tmp_path, php_audit):
    corrupt = tmp_path / "corrupt.pdf"
    corrupt.write_bytes(b"%PDF-corrupt")
    body = php_audit(corrupt, live_analyzer)
    assert body["ok"] is False
    assert "PDF" in body["error"]
    assert php_audit(integration_pdf, live_analyzer)["ok"] is True

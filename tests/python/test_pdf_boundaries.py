"""Boundary-value tests for parser limits, using synthetic documents only."""
import pymupdf
import pytest

from fact_extractor import extract_text_from_pdf


def document(pages=1, text="Main diagnosis: I25.1", encrypted=False):
    with pymupdf.open() as pdf:
        for _ in range(pages):
            page = pdf.new_page()
            if text:
                page.insert_text((40, 40), text)
        if encrypted:
            return pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                               owner_pw="owner-test", user_pw="reader-test")
        return pdf.tobytes()


@pytest.mark.parametrize("pages,accepted", [(1, True), (2, True), (3, False)])
def test_page_count_at_boundary(pages, accepted):
    data = document(pages=pages)
    if accepted:
        assert "I25.1" in extract_text_from_pdf(data, max_pages=2)
    else:
        with pytest.raises(ValueError, match="страниц"):
            extract_text_from_pdf(data, max_pages=2)


@pytest.mark.parametrize("difference,accepted", [(-1, False), (0, True), (1, True)])
def test_text_length_at_boundary(difference, accepted):
    data = document()
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        count = len(pdf[0].get_text())
    if accepted:
        assert extract_text_from_pdf(data, max_chars=count + difference)
    else:
        with pytest.raises(ValueError, match="объём текста"):
            extract_text_from_pdf(data, max_chars=count + difference)


def test_password_protected_pdf_is_rejected():
    with pytest.raises(ValueError, match="паролем"):
        extract_text_from_pdf(document(encrypted=True))


def test_pdf_without_text_layer_is_rejected():
    with pytest.raises(ValueError, match="текстового слоя"):
        extract_text_from_pdf(document(text=""))

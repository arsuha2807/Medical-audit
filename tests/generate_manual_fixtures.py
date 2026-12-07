"""Create small synthetic files for repeatable manual tests; no patient data."""
from pathlib import Path
import html

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".cache" / "testing" / "fixtures"


def make_pdf(name, text="", protected=False):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        if text:
            page.insert_htmlbox(pymupdf.Rect(40, 40, 550, 780),
                                html.escape(text).replace("\n", "<br>"))
        options = {}
        if protected:
            options.update(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                           owner_pw="test-owner", user_pw="test-reader")
        pdf.save(OUTPUT / name, **options)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    make_pdf("good_I25.pdf", "СИНТЕТИЧЕСКИЙ ТЕСТОВЫЙ ДОКУМЕНТ. ДАННЫХ ПАЦИЕНТА НЕТ.\n"
             "Основной диагноз: I25.1\nАСК 75 мг 1 раз в сутки\nАторвастатин 40 мг\nЛПНП: 1,5 ммоль/л")
    make_pdf("invalid_dose_I25.pdf", "Основной диагноз: I25.1\nАСК 900 мг 1 раз в сутки\nАторвастатин 40 мг")
    make_pdf("unknown_Z99.pdf", "Main diagnosis: Z99.9\naspirin 75 mg")
    make_pdf("no_diagnosis.pdf", "SYNTHETIC QA DOCUMENT\naspirin 75 mg")
    make_pdf("no_text.pdf")
    make_pdf("protected.pdf", "Main diagnosis: I25.1", protected=True)
    make_pdf("negated_I21.pdf", "Основной диагноз: I21.0\nЭхоКГ не выполнено. Планируется КАГ.")
    (OUTPUT / "corrupt.pdf").write_bytes(b"%PDF-corrupt")
    (OUTPUT / "invalid.txt").write_text("This is not a PDF", encoding="utf-8")
    original = (OUTPUT / "good_I25.pdf").read_bytes()
    (OUTPUT / "large_over_limit.pdf").write_bytes(original + b" " * (10_485_761 - len(original)))
    batch = OUTPUT / "batch"
    batch.mkdir(exist_ok=True)
    for number in range(1, 22):
        (batch / f"sample-{number:02}.pdf").write_bytes(original)
    print(f"Created 10 synthetic fixtures and 21 batch copies: {OUTPUT}")


if __name__ == "__main__":
    main()

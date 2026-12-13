import pymupdf


def extract_document(data: bytes, max_pages: int = 200, max_chars: int = 500_000):
    if not data.startswith(b"%PDF-"):
        raise ValueError("Файл не является PDF.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("PDF защищён паролем.")
            if len(doc) > max_pages:
                raise ValueError(f"PDF содержит больше {max_pages} страниц.")
            parts, size, layout, offset = [], 0, [], 0
            for page in doc:
                textpage = page.get_textpage()
                part = page.get_text(textpage=textpage)
                if not part.strip() and (page.get_images() or page.get_drawings()):
                    # Reject huge scans before rendering; never silently skip an unreadable page.
                    if page.rect.width * page.rect.height * (200 / 72) ** 2 > 20_000_000:
                        raise ValueError("Слишком большая сканированная страница.")
                    try:
                        ocr = page.get_textpage_ocr(language="rus+eng", dpi=200, full=True)
                        textpage = ocr
                        part = page.get_text(textpage=textpage)
                    except Exception as error:
                        raise ValueError("Не удалось распознать сканированную страницу.") from error
                    if not part.strip():
                        raise ValueError("Не удалось распознать текст сканированной страницы.")
                size += len(part)
                if size > max_chars:
                    raise ValueError("Слишком большой объём текста в PDF.")
                # Use the same TextPage for text and geometry, including OCR. Never guess coordinates.
                lines = []
                reconstructed = []
                position = 0
                for block in page.get_text("rawdict", textpage=textpage)["blocks"]:
                    for line in block.get("lines", []):
                        chars = [
                            dict(c, c=letter)
                            for span in line["spans"]
                            for c in span["chars"]
                            for letter in c["c"]
                        ]
                        value = "".join(c["c"] for c in chars)
                        reconstructed.append(value + "\n")
                        lines.append((position, position + len(value), chars))
                        position += len(value) + 1
                if "".join(reconstructed) != part:
                    lines = []  # This page remains viewable, but no invented geometry.
                layout.append((page.number + 1, offset, lines, tuple(page.rect), tuple(page.rotation_matrix)))
                parts.append(part)
                offset += len(part) + 1
    except (pymupdf.FileDataError, pymupdf.EmptyFileError) as error:
        raise ValueError("PDF повреждён или не читается.") from error
    text = "\n".join(parts)
    if not text.strip():
        raise ValueError("PDF не содержит текстового слоя. Нужен OCR или текстовый PDF.")
    return text, layout


def locate_span(layout, start, end):
    boxes = []
    for number, offset, lines, page_rect, rotation in layout:
        rect = pymupdf.Rect(page_rect)
        for left, right, chars in lines:
            a, b = max(start - offset, left), min(end - offset, right)
            if a >= b:
                continue
            # PyMuPDF rawdict offsets are character offsets, not bytes.
            selected = chars[a - left : b - left]
            if not selected:
                continue
            bounds = pymupdf.Rect(selected[0]["bbox"])
            for char in selected[1:]:
                bounds |= pymupdf.Rect(char["bbox"])
            bounds = (bounds * pymupdf.Matrix(*rotation)) & rect
            if not bounds.is_empty:
                boxes.append(
                    {
                        "page": number,
                        "x": round((bounds.x0 - rect.x0) / rect.width, 6),
                        "y": round((bounds.y0 - rect.y0) / rect.height, 6),
                        "w": round(bounds.width / rect.width, 6),
                        "h": round(bounds.height / rect.height, 6),
                    }
                )
    return boxes

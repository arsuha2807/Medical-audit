FROM python:3.13-slim-bookworm
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng tzdata \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,target=/root/.cache/pip pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt /app/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt && pip check
COPY backend-python/ /app/
RUN useradd --create-home audit && mkdir -p /var/lib/medaudit/guidelines /models \
    && chown audit:audit /var/lib/medaudit/guidelines /models
USER audit
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata
RUN python -c "import api.main, guidelines.worker, guidelines.compiler, models.setup"
EXPOSE 8001
CMD ["python", "-m", "api.main"]

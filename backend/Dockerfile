FROM python:3.12-slim
WORKDIR /service
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/service/backend
COPY requirements.txt requirements-rag.txt /service/backend/
RUN pip install --no-cache-dir -r backend/requirements.txt \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.6,<3" \
    && pip install --no-cache-dir "sentence-transformers>=4,<6"
RUN useradd --system --uid 10001 tripwise
COPY app /service/backend/app
COPY alembic /service/backend/alembic
COPY alembic.ini /service/backend/alembic.ini
USER tripwise
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]


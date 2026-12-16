FROM python:3.12-slim
WORKDIR /app
COPY services/pipeline/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home pipeline
COPY libs/day28_common /app/day28_common
COPY services/pipeline/app /app/app
USER 10001
HEALTHCHECK --interval=10s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

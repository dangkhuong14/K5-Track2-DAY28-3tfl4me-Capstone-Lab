FROM python:3.12-slim
WORKDIR /app
COPY services/mcp-actions/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home app
COPY libs/day28_common /app/day28_common
COPY services/mcp-actions/app /app/app
COPY services/mcp-actions/tests /app/tests
USER 10001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

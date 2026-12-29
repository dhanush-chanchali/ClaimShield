# Hardened production entrypoint image (alias to Gateway service)
FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd -r claimshield -g 10001 \
    && useradd -r -g claimshield -u 10001 -m claimshield

COPY pyproject.toml README.md ./
COPY services ./services
COPY prompts ./prompts
COPY mcp_server ./mcp_server
COPY evals ./evals
COPY training/artifacts ./training/artifacts
COPY data/sample ./data/sample

RUN pip install --no-cache-dir -e . \
    && mkdir -p /app/logs /app/data/chroma \
    && chown -R claimshield:claimshield /app

USER claimshield

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "services.gateway.app:app", "--host", "0.0.0.0", "--port", "8000"]

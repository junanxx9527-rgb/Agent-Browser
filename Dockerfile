FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AGENT_BROWSER_ENV=production \
    AGENT_BROWSER_CORS_ORIGIN=* \
    AGENT_BROWSER_MAX_BODY_BYTES=1048576

WORKDIR /app
COPY . /app

RUN useradd --create-home --shell /usr/sbin/nologin appuser
USER appuser

EXPOSE 8765
CMD ["python", "scripts/run_server.py", "--host", "0.0.0.0", "--port", "8765"]

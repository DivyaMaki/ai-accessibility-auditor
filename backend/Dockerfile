# syntax=docker/dockerfile:1

# axe-core is an npm package; copy just its browser script into the image.
FROM node:22-slim AS axe
ARG AXE_VERSION=4.14.1
WORKDIR /axe
RUN npm install --no-audit --no-fund axe-core@${AXE_VERSION}

FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    AXE_SCRIPT_PATH=/app/vendor/axe.min.js \
    CHROMIUM_NO_SANDBOX=1

WORKDIR /app

# libatomic1: Playwright's bundled Node needs it and the slim image lacks it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && playwright install --with-deps chromium

COPY --from=axe /axe/node_modules/axe-core/axe.min.js /app/vendor/axe.min.js
COPY . .

# Run as an unprivileged user. Chromium's own sandbox needs kernel features
# containers usually lack, hence CHROMIUM_NO_SANDBOX=1 (see DEPLOYMENT.md).
RUN useradd --create-home appuser \
 && mkdir -p screenshots reports logs \
 && chown -R appuser /app /ms-playwright
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
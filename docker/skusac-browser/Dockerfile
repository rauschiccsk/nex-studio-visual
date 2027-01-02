# DEV-978 — the browser of Skúšač UAT: the official Playwright image (Chromium and every system library it needs) and
# the Playwright package of the SAME version, which the official image leaves out. The one version below moves both:
# the package drives exactly the browser build the image carries. Built by scripts/deploy-prod.sh beside the backend
# image and tagged with the version of NEX Studio Visual (backend/services/skusac/browser.py: browser_image).
ARG PLAYWRIGHT_VERSION=1.58.0
FROM mcr.microsoft.com/playwright/python:v${PLAYWRIGHT_VERSION}-noble
ARG PLAYWRIGHT_VERSION
RUN pip install --no-cache-dir --break-system-packages "playwright==${PLAYWRIGHT_VERSION}"
# DEV-1392 — Tester prints a downloaded file (browser_worker.op_print_file): LibreOffice prints a document to PDF as a
# person prints it, poppler tells its fonts and pages and draws the pages. In the fenced browser, not the backend:
# the file is what the app tried made.
RUN apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils libreoffice-writer-nogui libreoffice-calc-nogui \
    && rm -rf /var/lib/apt/lists/*
USER pwuser

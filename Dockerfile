# App image (api + worker). Playwright base image = Chromium + system libraries for Linux.
# Version must match playwright==1.48.* in requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BROWSER_CHANNEL=

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# .env is NOT copied (see .dockerignore): docker-compose passes it at runtime.
COPY . .

EXPOSE 8000
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORTAL_DATA_DIR=/app/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server/ ./server/
COPY assets/ ./assets/
COPY index.html admin.html config.json ./

RUN mkdir -p /app/data

EXPOSE 80

CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "80"]
